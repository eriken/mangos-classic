#!/usr/bin/env bash
# Run playerbots' built-in bot tests on the local server, with no client, and report the results.
#
# Usage: singleplayer/bottest.sh list [<category> [<word> ...]]
#        singleplayer/bottest.sh list --refresh
#        singleplayer/bottest.sh [--timeout <s>] [--every <s>] <test> [<test> ...]
#
#   list         find tests to run. With no category: the categories (dungeons, quests, movement,
#                characters, other) and their counts. With a category: its tests as a tree (for
#                dungeons: dungeon > boss > test names; for quests: continent > zone > quest > test
#                names), folded into counts until it fits in 100 lines. Words narrow it down: only
#                tests whose name or place contains every word, e.g. "list dungeons ragefire" or
#                "list quests elwynn". The names come from a cached list, <root>/server/logs/bottest/
#                tests.txt, which is remade when the server is rebuilt; --refresh remakes it (after
#                singleplayer/db.sh update, say).
#   <test>       a test name, or a name prefix that runs every match; "<prefix> <n>" runs n random
#                matches (quote it). Dungeon test parties are two levels above the boss
#                (60 at most, and 60 for raids), in rare gear; raids get the best of their tier.
#                scenario_clear_<dungeon> goes from the entrance through every boss.
#   --timeout    stop waiting after this many seconds (default 7200); unfinished tests are reported
#   --every      seconds between status reports while tests run (default 30)
#
# The tests run on the normal server (built with the test framework by build.sh), sent through its
# remote console (singleplayer/ra.py). If the server is not running, it is started and left running.
# Tests make temporary bots on the random-bot accounts and
# the framework deletes them when each test ends.
#
# Every line is timestamped. It says first whether the server was up or had to be started. While tests
# run it prints each attempt's start, party (bot count; name, level, race, class, talent points per
# tree and tank/healer role per bot), party deaths and revivals, and verdict as they happen, and every
# --every seconds a status report: how many tests wait, run and are done, and per running attempt its
# leader, age and step, or while it fights: combat, target, the target's health and distance. An ABORT
# is retried by the framework, up to three attempts in all. The summary, per attempt (so repeats of
# one test stay apart) its verdict, party, deaths and revivals, also goes to
# <root>/server/logs/bottest/<time>.txt.
set -euo pipefail

REPO="$(cd "$(dirname "$0")/.." && pwd)"
ROOT="${WOW_CLASSIC_ROOT:-$(dirname "$REPO")}"
SERVER="$ROOT/server"
OUTDIR="$SERVER/logs/bottest"
CATALOG="$OUTDIR/tests.txt"
LOG="$SERVER/logs/mangosd-stdout.log"
MYSQL_BIN="$(brew --prefix mysql@8.4)/bin"
GAME_PORT=8085

die() { echo "bottest.sh: $*" >&2; exit 1; }
say() { echo "[$(date +%H:%M:%S)] $*"; }
stamp() { while IFS= read -r line; do say "$line"; done; }  # timestamp each line of stdin
usage() {
  die "usage: singleplayer/bottest.sh list [<category> [<word> ...]] | list --refresh | [--timeout <s>] <test> ..."
}
ra() { python3 "$REPO/singleplayer/ra.py" "$@"; }

use_server() {  # start the server unless it runs; it stays up afterwards
  if lsof -nP -iTCP:"$GAME_PORT" -sTCP:LISTEN >/dev/null 2>&1; then
    local pid up
    pid="$(lsof -nP -tiTCP:"$GAME_PORT" -sTCP:LISTEN 2>/dev/null | head -1)"
    up="$(ps -o etime= -p "$pid" 2>/dev/null | tr -d ' ')"
    say "Server: up${up:+ (for $up)}, using it."
  else
    say "Server: not running, starting it (it stays up afterwards)..."
    local t0=$SECONDS
    "$REPO/singleplayer/server.sh" start | stamp
    say "Server: up after $(( SECONDS - t0 )) s."
  fi
  local reply
  reply="$(ra "rndbot runtest pending")" \
    || die "can't reach the remote console; restart the server so it picks up Ra.Enable (singleplayer/server.sh restart)"
  [[ "$reply" == *pendingTests* ]] \
    || die "the server has no test framework; rebuild (singleplayer/build.sh) and restart it. It said: $reply"
}
trap 'exit 130' INT TERM

show_list() {
  MYSQL="$MYSQL_BIN/mysql" exec python3 "$REPO/singleplayer/bottest-list.py" "$CATALOG" "$SERVER/data/dbc" "$@"
}

mkdir -p "$OUTDIR"

# ---- list ----
if [[ "${1:-}" == list ]]; then
  shift
  refresh=0
  [[ "${1:-}" == --refresh ]] && { refresh=1; shift; (( $# )) && usage; }
  if (( ! refresh )) && [[ -s "$CATALOG" && "$CATALOG" -nt "$SERVER/bin/mangosd" ]]; then
    show_list "$@"
  fi
  use_server
  echo "Making the list of tests..."
  # A count on a list raises its 200-line limit (our playerbots change).
  ra "rndbot runtest ? * 100000" | sed -n 's/^  //p' > "$CATALOG.new"
  [[ -s "$CATALOG.new" ]] || die "the server listed no tests"
  mv "$CATALOG.new" "$CATALOG"
  echo "Listed $(wc -l < "$CATALOG" | tr -d ' ') tests in $CATALOG"
  echo
  show_list "$@"
fi

# ---- run ----
TIMEOUT=7200
EVERY=30
TESTS=()
while (( $# )); do
  case "$1" in
    --timeout) [[ "${2:-}" =~ ^[0-9]+$ ]] || usage; TIMEOUT="$2"; shift ;;
    --every) [[ "${2:-}" =~ ^[1-9][0-9]*$ ]] || usage; EVERY="$2"; shift ;;
    -*) usage ;;
    *) TESTS+=("$1") ;;
  esac
  shift
done
(( ${#TESTS[@]} )) || usage

use_server

# The server keeps every test it was given in one list, in order, until it stops. Lines:
#   "  <waiting|in-flight|completed> x<retries> ["<result>"] [age=<n>s] queued=<unix time> <name>"
#   (and " host=<bot>" while in flight: the bot that runs that attempt, our playerbots change)
# Ours are the entries each of our queue commands added, by position, so a test someone else queues
# meanwhile is not taken for ours; their hosts tell our attempts in the log from other runs of the
# same test.
pending() { ra "rndbot runtest pending" | grep -a '^  ' || true; }
offset=$(wc -c < "$LOG" | tr -d ' ')
POS=()
for t in "${TESTS[@]}"; do
  n0=$(pending | grep -c . || true)
  ra "rndbot runtest $t" | stamp
  n1=$(pending | grep -c . || true)
  for (( i = n0 + 1; i <= n1; i++ )); do POS+=("$i"); done
done
expected=${#POS[@]}
(( expected )) || die "no tests were queued"
SEL="$(printf '%sp;' "${POS[@]}")"
ours() { pending | sed -n "$SEL"; }
HOSTS=" "
track() {  # sets LIST to our entries and adds their hosts to HOSTS; not in a subshell
  LIST="$(ours)"
  local h
  for h in $(grep -o 'host=[^ ]*' <<< "$LIST" | cut -d= -f2); do
    [[ "$HOSTS" == *" $h "* ]] || HOSTS+="$h "
  done
}
say "Queued $expected test(s); status every $EVERY s."

# The server's log since we queued, read for our attempts only (their host bots, from track):
#   [TestAction] Bot <bot> starting test: <test> at <unix time>
#   [TestAction] Bot <bot> cmd[<n>]: <command> => <RESULT> <message>
#   [TestParty] <test> | <leader> | <count> bot(s): ...
#   [TestDeath] <test> | <leader> | <bot> (<class>) died, last seen with ..., attacked by ...
#   [TestRevive] <test> | <leader> | <bot> (<class>) revived after <n>s dead, ...
#   [TestBoss] <test> | <leader> | <boss> killed (<n> of <count>) <n>s into the test; ...
#   [TestAction] Bot <bot> observing test <test>, elapsed <n>s, ..., combat: <yes|no>, target: <...>
#   [TestAction] Bot <bot> test <VERDICT>: <message>
# mode=events prints one line per start, party, death, revival, boss kill and verdict; mode=status one line per
# running attempt; mode=summary one line per attempt, with its party, deaths and revivals.
scan() {
  tail -c +"$(( offset + 1 ))" "$LOG" | awk -v mode="$1" -v hosts="$HOSTS" '
    function toll(j) { return " [" deaths[j] + 0 " died, " revivals[j] + 0 " revived]" }
    BEGIN { n = split(hosts, a, " "); for (i = 1; i <= n; i++) ours[a[i]] = 1 }
    /^\[TestAction\] Bot [^ ]+ starting test: / {
      if (!($3 in ours)) next
      k++; att[$3] = k; test[k] = $6; lead[k] = $3; step[k] = "starting"
      if (mode == "events") print "start    " $6 " (leader " $3 ")"
      next
    }
    /^\[TestAction\] Bot [^ ]+ cmd\[/ {
      if (!($3 in att)) next
      s = $0; sub(/^[^:]*: /, "", s); sub(/ => .*/, "", s)
      if (length(s) > 50) s = substr(s, 1, 47) "..."
      step[att[$3]] = s; next
    }
    /^\[TestParty\] / {
      line = $0; sub(/^\[TestParty\] /, "", line); split(line, f, / \| /)
      if (!(f[2] in att)) next
      party[att[f[2]]] = f[3]
      if (mode == "events") print "party    " f[1] " (leader " f[2] "): " f[3]
      next
    }
    /^\[Test(Death|Revive)\] / {
      split($0, f, / \| /)
      if (!(f[2] in att)) next
      j = att[f[2]]; died = ($1 == "[TestDeath]")
      if (died) deaths[j]++; else revivals[j]++
      life[j] = life[j] "         " (died ? "death: " : "revival: ") f[3] "\n"
      if (mode == "events") printf "%-8s %s (leader %s): %s\n", (died ? "death" : "revival"), test[j], lead[j], f[3]
      next
    }
    /^\[TestBoss\] / {
      split($0, f, / \| /)
      if (!(f[2] in att)) next
      j = att[f[2]]
      life[j] = life[j] "         boss: " f[3] "\n"
      if (mode == "events") printf "%-8s %s (leader %s): %s\n", "boss", test[j], lead[j], f[3]
      next
    }
    /^\[TestAction\] Bot [^ ]+ observing test / {
      if (!($3 in att)) next
      j = att[$3]; o = $0
      e = o; sub(/.*elapsed /, "", e); sub(/s,.*/, "", e)
      c = o; sub(/.*combat: /, "", c); sub(/,.*/, "", c)
      t = o; sub(/.*, target: /, "", t)
      if (t ~ / HP=/) {
        hp = t; sub(/.* HP=/, "", hp); sub(/ .*/, "", hp)
        d = t; sub(/^[^=]* HP=[^ ]* dist=/, "", d); sub(/ .*/, "", d)
        sub(/ HP=.*/, "", t); t = t " " hp " at " int(d + 0.5) " yd"
      } else sub(/ .*/, "", t)
      p = o; sub(/.*, party: /, "", p); sub(/;.*/, "", p)
      fight[j] = "observing " e "s, party " p "; leader " ($0 ~ /alive: no/ ? "dead" : "combat " c) ", target " t
      next
    }
    /^\[TestAction\] Bot [^ ]+ test [A-Z]+: / {
      if (!($3 in att)) next
      j = att[$3]; v = $5; sub(/:$/, "", v); m = $0; sub(/^[^:]*: /, "", m)
      verdict[j] = v; msg[j] = m; delete att[$3]
      if (mode == "events") printf "%-8s %s (leader %s): %s%s\n", v, test[j], lead[j], m, toll(j)
      next
    }
    END {
      for (j = 1; j <= k; j++) {
        if (mode == "status" && !(j in verdict))
          print "  running  " test[j] " (leader " lead[j] "): " (j in fight ? fight[j] : "step: " step[j])
        if (mode == "summary") {
          printf "%-8s %s (leader %s)%s\n", (j in verdict ? verdict[j] : "UNFINISHED"), test[j], lead[j], (j in msg ? ": " msg[j] : ", last step: " step[j]) toll(j)
          if (j in party) print "         party: " party[j]
          if (j in life) printf "%s", life[j]
        }
      }
    }'
}

status() {
  local list=$LIST w r d pass
  w=$(grep -c '^  waiting ' <<< "$list" || true)
  r=$(grep -c '^  in-flight ' <<< "$list" || true)
  d=$(grep -c '^  completed ' <<< "$list" || true)
  pass=$(grep -c '^  completed [^ ]* "PASS"' <<< "$list" || true)
  say "status: $r running, $w waiting, $d of $expected done ($pass PASS), $(( SECONDS - start )) s in"
  scan status | stamp
}

start=$SECONDS
shown=0
last_status=$SECONDS
while :; do
  track
  lines=$(scan events)
  count=$(grep -c . <<< "$lines" || true)
  if (( count > shown )); then
    tail -n +"$(( shown + 1 ))" <<< "$lines" | stamp
    shown=$count
  fi
  [[ "$(grep -c '^  completed ' <<< "$LIST" || true)" -ge "$expected" ]] && break
  if (( SECONDS - start >= TIMEOUT )); then
    say "Stopped waiting after $TIMEOUT s; unfinished tests are marked below." >&2
    break
  fi
  if (( SECONDS - last_status >= EVERY )); then
    status
    last_status=$SECONDS
  fi
  sleep 5
done

# A word per line in, "7 PASS, 1 ABORT" out.
tally() { sort | uniq -c | sort -rn | awk '{ printf "%s%s %s", (NR > 1 ? ", " : ""), $1, $2 } END { print "" }'; }
# Each of our entries' result: the verdict of a completed one, else its state (WAITING, IN-FLIGHT).
entry_results() {
  local state retries rest result
  while read -r state retries rest; do
    if [[ "$state" == completed ]]; then
      result="${rest#\"}"; echo "${result%%\"*}"
    else
      tr '[:lower:]' '[:upper:]' <<< "$state"
    fi
  done
}

STAMP="$(date +%Y%m%d-%H%M%S)"
track
{
  list=$LIST
  echo "Bot test run $STAMP: $(grep -c '^  completed ' <<< "$list" || true) of $expected test(s) finished in $(( SECONDS - start )) s"
  echo "Tests:    $(entry_results <<< "$list" | tally)"
  echo "Attempts: $(scan summary | awk '!/^ / { print $1 }' | tally)"
  scan summary
} | tee "$OUTDIR/$STAMP.txt" | stamp
