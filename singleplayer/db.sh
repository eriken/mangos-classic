#!/usr/bin/env bash
# Install or update the server's databases with classic-db's InstallFullDB.sh.
#
# Usage: singleplayer/db.sh install [--force] | update
#   install   create the MySQL user mangos/mangos (upstream's local default) and the databases
#             classicmangos, classiccharacters, classicrealmd and classiclogs; fill them from
#             <root>/classic-db and this repo's sql/, plus the playerbots tables from
#             <root>/playerbots/sql. About 3.5 minutes. Refuses if the databases exist.
#   --force   replace existing databases. This deletes every character and account (a backup of
#             them is written first).
#   update    after merging upstream: back up characters and accounts, reinstall the world database
#             (game content only; characters and accounts are kept), reapply the playerbots world
#             tables, then apply new core SQL updates to all four databases. About 3 minutes.
#             New playerbots *character* tables are not applied: update-upstream.sh lists changed
#             playerbots SQL so they can be applied by hand.
# Backups go to <root>/server/backups.
# Environment: MYSQL_ROOT_USER (default root) and MYSQL_ROOT_PASSWORD (default empty) are the
# MySQL admin login used by install. Homebrew's MySQL has root without a password.
set -euo pipefail

REPO="$(cd "$(dirname "$0")/.." && pwd)"
ROOT="${WOW_CLASSIC_ROOT:-$(dirname "$REPO")}"
CLASSIC_DB="$ROOT/classic-db"
PLAYERBOTS="$ROOT/playerbots"
BACKUPS="$ROOT/server/backups"
DATABASES=(classicmangos classiccharacters classicrealmd classiclogs)

die() { echo "db.sh: $*" >&2; exit 1; }

COMMAND="${1:-}"
FORCE=no
[[ "${2:-}" == --force ]] && FORCE=yes
[[ "$COMMAND" == install || "$COMMAND" == update ]] || die "usage: singleplayer/db.sh install [--force] | update"

[[ -x "$CLASSIC_DB/InstallFullDB.sh" ]] || die "no classic-db checkout at $CLASSIC_DB"
[[ -d "$PLAYERBOTS/sql/world" ]] || die "no playerbots checkout at $PLAYERBOTS"
MYSQL_BIN="$(brew --prefix mysql@8.4 2>/dev/null)/bin"
[[ -x "$MYSQL_BIN/mysql" ]] || die "mysql@8.4 not found (brew install mysql@8.4)"
if pgrep -x mangosd >/dev/null || pgrep -x realmd >/dev/null; then
  die "a server is running; stop it first (singleplayer/server.sh stop)"
fi

as_mangos() { MYSQL_PWD=mangos "$MYSQL_BIN/$1" -umangos "${@:2}"; }
db_exists() { [[ -n "$(as_mangos mysql -N -e "SHOW DATABASES LIKE '$1'" 2>/dev/null)" ]]; }

backup() {  # characters and accounts: everything a reinstall would lose
  mkdir -p "$BACKUPS"
  local file="$BACKUPS/$(date +%Y%m%d-%H%M%S)-characters-realmd.sql.gz"
  as_mangos mysqldump --single-transaction --no-tablespaces --databases classiccharacters classicrealmd \
    | gzip > "$file"
  echo "Backup of characters and accounts: $file"
}

write_installer_config() {
  # InstallFullDB.sh reads InstallFullDB.config from its own folder (the file is gitignored there).
  cat > "$CLASSIC_DB/InstallFullDB.config" <<EOF
# Written by mangos-classic/singleplayer/db.sh; rewritten on every run.
MYSQL_HOST="localhost"
MYSQL_PORT="3306"
MYSQL_USERNAME="mangos"
MYSQL_PASSWORD="mangos"
MYSQL_USERIP="localhost"
WORLD_DB_NAME="classicmangos"
REALM_DB_NAME="classicrealmd"
CHAR_DB_NAME="classiccharacters"
LOGS_DB_NAME="classiclogs"
MYSQL_PATH="$MYSQL_BIN/mysql"
MYSQL_DUMP_PATH="$MYSQL_BIN/mysqldump"
CORE_PATH="$REPO"
LOCALES="NO"
FORCE_WAIT="NO"
DEV_UPDATES="NO"
AHBOT="NO"
PLAYERBOTS_DB="YES"
EOF
}

check_result() {  # the installer reports some failures only in its output; check the databases
  local db
  count() { as_mangos mysql -N -e \
    "SELECT COUNT(*) FROM information_schema.tables WHERE table_schema='$1' $2" 2>/dev/null; }
  for db in "${DATABASES[@]}"; do
    (( $(count "$db" "") > 0 )) || die "database $db is missing or empty"
  done
  (( $(count classicmangos "AND table_name LIKE 'ai_playerbot%'") > 0 )) || die "playerbots world tables missing"
  (( $(count classiccharacters "AND table_name LIKE 'ai_playerbot%'") > 0 )) || die "playerbots character tables missing"
}

install() {
  local root_user="${MYSQL_ROOT_USER:-root}" existing=() db
  export MYSQL_PWD="${MYSQL_ROOT_PASSWORD:-}"
  "$MYSQL_BIN/mysqladmin" -u"$root_user" ping >/dev/null 2>&1 \
    || die "cannot reach MySQL as $root_user (is it running? brew services start mysql@8.4)"
  for db in "${DATABASES[@]}"; do
    [[ -n "$("$MYSQL_BIN/mysql" -u"$root_user" -N -e "SHOW DATABASES LIKE '$db'")" ]] && existing+=("$db")
  done
  if (( ${#existing[@]} > 0 )); then
    [[ "$FORCE" == yes ]] || die "these databases already exist: ${existing[*]}. --force replaces them and deletes every character and account."
    db_exists classiccharacters && db_exists classicrealmd && backup
  fi

  write_installer_config
  echo "classic-db: $(git -C "$CLASSIC_DB" rev-parse --short HEAD) ($(git -C "$CLASSIC_DB" branch --show-current))"
  ( cd "$CLASSIC_DB"
    export PATH="$MYSQL_BIN:$PATH" PLAYERBOTS_SQL_PATH="$PLAYERBOTS/sql"
    # -InstallAll <user> <password> DeleteAll. An empty password would vanish from the argument
    # list (the installer passes its arguments on unquoted), so then the confirmation goes in on stdin.
    if [[ -n "$MYSQL_PWD" ]]; then
      ./InstallFullDB.sh -InstallAll "$root_user" "$MYSQL_PWD" DeleteAll </dev/null
    else
      echo DeleteAll | ./InstallFullDB.sh -InstallAll "$root_user"
    fi )
  unset MYSQL_PWD
  check_result
  echo "Databases installed: ${DATABASES[*]}"
}

update() {
  local db f
  for db in "${DATABASES[@]}"; do
    db_exists "$db" || die "database $db does not exist; run singleplayer/db.sh install"
  done
  backup
  write_installer_config
  echo "classic-db: $(git -C "$CLASSIC_DB" rev-parse --short HEAD), playerbots: $(git -C "$PLAYERBOTS" rev-parse --short HEAD)"
  ( cd "$CLASSIC_DB"
    export PATH="$MYSQL_BIN:$PATH"
    echo "== World database: reinstall from classic-db"
    ./InstallFullDB.sh -World </dev/null
    # The world reinstall leaves the playerbots tables alone but recreates the loot tables their
    # indexes are on; every world file drops and recreates its own tables, so all of them rerun.
    echo "== Playerbots world tables"
    for f in "$PLAYERBOTS"/sql/world/*.sql "$PLAYERBOTS"/sql/world/classic/*.sql; do
      echo "  - $(basename "$f")"
      as_mangos mysql classicmangos < "$f"
    done
    echo "== Core updates for all databases"
    ./InstallFullDB.sh -UpdateCore </dev/null )
  check_result
  echo "Databases updated: ${DATABASES[*]}"
}

our_world_changes() {  # singleplayer/sql/world/*.sql, each of which can run more than once
  local f
  for f in "$REPO"/singleplayer/sql/world/*.sql; do
    echo "Our world change: $(basename "$f")"
    as_mangos mysql classicmangos < "$f"
  done
}

our_character_changes() {  # singleplayer/sql/characters/*.sql, likewise
  local f
  for f in "$REPO"/singleplayer/sql/characters/*.sql; do
    echo "Our characters change: $(basename "$f")"
    as_mangos mysql classiccharacters < "$f"
  done
}

"$COMMAND"
our_world_changes
our_character_changes
# The bots' travel paths came back as playerbots ships them: the next server start works them out again.
rm -f "$ROOT/server/data/.travel-paths-current"
