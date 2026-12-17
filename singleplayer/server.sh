#!/usr/bin/env bash
# Start, stop and check the login server (realmd) and game server (mangosd) in the background.
#
# Usage: singleplayer/server.sh start|stop|restart|status
#   start    regenerate the config (configure.sh), start realmd, then mangosd, and wait until
#            mangosd has loaded the world (its "SERVER STARTUP TIME" line: about a minute)
#   stop     stop mangosd (it saves every player and bot first), then realmd
#   status   what runs, and how many characters are online
# Output goes to <root>/server/logs; process ids to <root>/server/run.
set -euo pipefail

REPO="$(cd "$(dirname "$0")/.." && pwd)"
ROOT="${WOW_CLASSIC_ROOT:-$(dirname "$REPO")}"
SERVER="$ROOT/server"
RUN="$SERVER/run"
LOGS="$SERVER/logs"
GAME_PORT=8085
LOGIN_PORT=3724

die() { echo "server.sh: $*" >&2; exit 1; }

pid_of() {  # pid_of <name>: the pid from its file, if that process is still running
  local f="$RUN/$1.pid"
  [[ -f "$f" ]] && kill -0 "$(cat "$f")" 2>/dev/null && cat "$f"
  return 0
}
listening() { lsof -nP -iTCP:"$1" -sTCP:LISTEN >/dev/null 2>&1; }

start_one() {  # start_one <name> <args...>
  local name="$1"; shift
  # exec keeps one process from here on, so $! is the server's own pid, not a wrapper's.
  ( cd "$SERVER/bin" && exec nohup "./$name" "$@" < /dev/null > "$LOGS/$name-stdout.log" 2>&1 ) &
  echo $! > "$RUN/$name.pid"
  sleep 1
  [[ "$(ps -p "$(cat "$RUN/$name.pid")" -o comm= 2>/dev/null)" == *"$name" ]] \
    || die "$name did not start as pid $(cat "$RUN/$name.pid") (log: $LOGS/$name-stdout.log)"
}

wait_port() {  # wait_port <name> <port> <seconds>
  local name="$1" port="$2" limit="$3" waited=0
  until listening "$port"; do
    if [[ -z "$(pid_of "$name")" ]]; then
      tail -15 "$LOGS/$name-stdout.log" >&2
      die "$name exited during startup (log: $LOGS/$name-stdout.log)"
    fi
    (( waited >= limit )) && die "$name did not open port $port within $limit s"
    sleep 2; waited=$(( waited + 2 ))
  done
  echo "$name: ready on 127.0.0.1:$port after ${waited} s"
}

wait_ready() {  # wait_ready <seconds>: mangosd opens its port early, so wait for its startup line
  local limit="$1" waited=0
  until grep -a -q 'SERVER STARTUP TIME' "$LOGS/mangosd-stdout.log" 2>/dev/null; do
    if [[ -z "$(pid_of mangosd)" ]]; then
      tail -15 "$LOGS/mangosd-stdout.log" >&2
      die "mangosd exited during startup (log: $LOGS/mangosd-stdout.log)"
    fi
    (( waited >= limit )) && die "mangosd did not finish loading within $limit s"
    sleep 2; waited=$(( waited + 2 ))
  done
  echo "mangosd: world loaded, ready on 127.0.0.1:$GAME_PORT after ${waited} s"
}

stop_one() {  # stop_one <name> <seconds>
  local name="$1" limit="$2" pid waited=0
  pid="$(pid_of "$name")"
  if [[ -z "$pid" ]]; then echo "$name: not running"; rm -f "$RUN/$name.pid"; return; fi
  kill -TERM "$pid"
  while kill -0 "$pid" 2>/dev/null; do
    (( waited >= limit )) && die "$name (pid $pid) still running after $limit s"
    sleep 1; waited=$(( waited + 1 ))
  done
  rm -f "$RUN/$name.pid"
  echo "$name: stopped after ${waited} s"
}

start() {
  [[ -x "$SERVER/bin/mangosd" ]] || die "no server in $SERVER/bin; run singleplayer/build.sh"
  [[ -f "$SERVER/data/.done-mmaps" ]] || die "no extracted data in $SERVER/data; run singleplayer/extract.sh"
  mkdir -p "$RUN" "$LOGS"
  for name in realmd mangosd; do
    [[ -n "$(pid_of "$name")" ]] && die "$name is already running (pid $(pid_of "$name"))"
  done
  for port in $LOGIN_PORT $GAME_PORT; do
    listening "$port" && die "port $port is in use by another program: $(lsof -nP -iTCP:"$port" -sTCP:LISTEN | awk 'NR==2 {print $1 " pid " $2}')"
  done
  "$REPO/singleplayer/configure.sh" >/dev/null
  start_one realmd -c ../etc/realmd.conf
  wait_port realmd $LOGIN_PORT 30
  start_one mangosd -c ../etc/mangosd.conf -p ../etc/aiplayerbot.conf
  wait_ready 300
}

stop() {
  stop_one mangosd 120
  stop_one realmd 30
}

status() {
  local name pid
  for name in realmd mangosd; do
    pid="$(pid_of "$name")"
    if [[ -n "$pid" ]]; then echo "$name: running, pid $pid"; else echo "$name: stopped"; fi
  done
  if [[ -n "$(pid_of mangosd)" ]]; then
    local online
    online="$("$(brew --prefix mysql@8.4)/bin/mysql" -umangos -pmangos -N -e \
      "SELECT COUNT(*) FROM classiccharacters.characters WHERE online = 1" 2>/dev/null || echo "?")"
    echo "characters online: $online (bots included)"
  fi
}

case "${1:-}" in
  start) start ;;
  stop) stop ;;
  restart) stop; start ;;
  status) status ;;
  *) die "usage: singleplayer/server.sh start|stop|restart|status" ;;
esac
