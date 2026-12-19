#!/usr/bin/env bash
# Replace all world bots with a fresh set at level 1 that has to level up by itself.
#
# Usage: singleplayer/worldbots.sh --delete-all
#   Deletes every character on the random-bot accounts (RNDBOT...), with their guilds, gear and mail,
#   then makes the 20 bots listed below. Your own characters are on other accounts and stay.
#   Restarts the server twice, so it ends running tests; it stays up afterwards.
set -euo pipefail

REPO="$(cd "$(dirname "$0")/.." && pwd)"
SQL=("$(brew --prefix mysql@8.4)/bin/mysql" -umangos -N classiccharacters)
export MYSQL_PWD=mangos

# race:class, 10 Alliance and 10 Horde, every class on each side. Keep the pairs different: the
# login manager hands out places per race and class.
BOTS=(
  human:warrior human:paladin dwarf:paladin dwarf:hunter dwarf:priest
  night-elf:rogue night-elf:druid night-elf:warrior gnome:mage gnome:warlock
  orc:warrior orc:hunter orc:shaman tauren:shaman tauren:druid
  troll:hunter troll:priest undead:mage undead:warlock undead:rogue
)

[[ "${1:-}" == "--delete-all" ]] || { sed -n '2,7s/^# \{0,1\}//p' "$0"; exit 1; }

count() {
  "${SQL[@]}" -e "SELECT COUNT(*) FROM characters c JOIN classicrealmd.account a ON a.id = c.account WHERE a.username LIKE 'RNDBOT%'"
}

echo "deleting $(count) bots"
"$REPO/singleplayer/server.sh" stop
# mangosd deletes the bots and their accounts at startup when it finds this; 2 = guild members too.
"${SQL[@]}" -e "INSERT INTO ai_playerbot_random_bots (owner, bot, time, validIn, event, value) VALUES (0, 0, UNIX_TIMESTAMP(), 1296000, 'bot_delete', 2)"
"$REPO/singleplayer/server.sh" start
left="$(count)"
(( left == 0 )) || { echo "worldbots.sh: $left bots were not deleted" >&2; exit 1; }

commands=()
for bot in "${BOTS[@]}"; do
  commands+=("rndbot create race=${bot%:*} class=${bot#*:} level=1")
done
"$REPO/singleplayer/ra.py" "${commands[@]}"

# The list of world bots is read once, at startup.
"$REPO/singleplayer/server.sh" restart
echo "world bots: $(count)"
