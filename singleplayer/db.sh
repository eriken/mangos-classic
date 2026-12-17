#!/usr/bin/env bash
# Install the server's databases with classic-db's InstallFullDB.sh.
#
# Creates the MySQL user mangos/mangos (upstream's local default) and the databases classicmangos,
# classiccharacters, classicrealmd and classiclogs, fills them from <root>/classic-db and this
# repo's sql/, and adds the playerbots tables from <root>/playerbots/sql. About 3.5 minutes.
#
# Usage: singleplayer/db.sh install [--force]
#   --force   replace databases that already exist. This deletes every character and account.
# Environment: MYSQL_ROOT_USER (default root) and MYSQL_ROOT_PASSWORD (default empty) are the
# MySQL admin login used to create the user and databases. Homebrew's MySQL has root without a
# password.
set -euo pipefail

REPO="$(cd "$(dirname "$0")/.." && pwd)"
ROOT="${WOW_CLASSIC_ROOT:-$(dirname "$REPO")}"
CLASSIC_DB="$ROOT/classic-db"
PLAYERBOTS="$ROOT/playerbots"
DATABASES=(classicmangos classiccharacters classicrealmd classiclogs)

die() { echo "db.sh: $*" >&2; exit 1; }

[[ "${1:-}" == install ]] || die "usage: singleplayer/db.sh install [--force]"
FORCE=no
[[ "${2:-}" == --force ]] && FORCE=yes

[[ -x "$CLASSIC_DB/InstallFullDB.sh" ]] || die "no classic-db checkout at $CLASSIC_DB"
[[ -d "$PLAYERBOTS/sql/world" ]] || die "no playerbots checkout at $PLAYERBOTS"
MYSQL_BIN="$(brew --prefix mysql@8.4 2>/dev/null)/bin"
[[ -x "$MYSQL_BIN/mysql" ]] || die "mysql@8.4 not found (brew install mysql@8.4)"

ROOT_USER="${MYSQL_ROOT_USER:-root}"
export MYSQL_PWD="${MYSQL_ROOT_PASSWORD:-}"
"$MYSQL_BIN/mysqladmin" -u"$ROOT_USER" ping >/dev/null 2>&1 \
  || die "cannot reach MySQL as $ROOT_USER (is it running? brew services start mysql@8.4)"

existing=()
for db in "${DATABASES[@]}"; do
  [[ -n "$("$MYSQL_BIN/mysql" -u"$ROOT_USER" -N -e "SHOW DATABASES LIKE '$db'")" ]] && existing+=("$db")
done
if (( ${#existing[@]} > 0 )) && [[ "$FORCE" != yes ]]; then
  die "these databases already exist: ${existing[*]}. --force replaces them and deletes every character and account."
fi
if pgrep -x mangosd >/dev/null || pgrep -x realmd >/dev/null; then
  die "a server is running; stop it first (singleplayer/server.sh stop)"
fi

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

echo "classic-db: $(git -C "$CLASSIC_DB" rev-parse --short HEAD) ($(git -C "$CLASSIC_DB" branch --show-current))"
cd "$CLASSIC_DB"
export PATH="$MYSQL_BIN:$PATH" PLAYERBOTS_SQL_PATH="$PLAYERBOTS/sql"
# -InstallAll <user> <password> DeleteAll. An empty password would vanish from the argument list
# (the installer passes its arguments on unquoted), so then the confirmation goes in on stdin.
if [[ -n "$MYSQL_PWD" ]]; then
  ./InstallFullDB.sh -InstallAll "$ROOT_USER" "$MYSQL_PWD" DeleteAll </dev/null
else
  echo DeleteAll | ./InstallFullDB.sh -InstallAll "$ROOT_USER"
fi

# The installer reports some failures only in its output; check the result instead.
unset MYSQL_PWD
tables() { "$MYSQL_BIN/mysql" -umangos -pmangos -N -e \
  "SELECT COUNT(*) FROM information_schema.tables WHERE table_schema='$1' $2" 2>/dev/null; }
for db in "${DATABASES[@]}"; do
  (( $(tables "$db" "") > 0 )) || die "database $db is missing or empty after the install"
done
(( $(tables classicmangos "AND table_name LIKE 'ai_playerbot%'") > 0 )) || die "playerbots world tables missing"
(( $(tables classiccharacters "AND table_name LIKE 'ai_playerbot%'") > 0 )) || die "playerbots character tables missing"
echo "Databases installed: ${DATABASES[*]}"
