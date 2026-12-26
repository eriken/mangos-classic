#!/usr/bin/env bash
# Make the world bots: level 1 characters that have to level up by themselves.
#
# Usage: singleplayer/worldbots.sh --add | --delete-all
#   --add         makes the bots of the list below that aren't there yet and keeps all others.
#                 Restarts the server once.
#   --delete-all  first deletes every character on the random-bot accounts (RNDBOT...), with their
#                 guilds, gear and mail. Your own characters are on other accounts and stay.
#                 Restarts the server twice.
#   A restart ends running tests; the server stays up afterwards.
#   A different number of bots also needs MinRandomBots and MaxRandomBots in config/aiplayerbot.conf.
set -euo pipefail

REPO="$(cd "$(dirname "$0")/.." && pwd)"
SQL=("$(brew --prefix mysql@8.4)/bin/mysql" -umangos -N classiccharacters)
export MYSQL_PWD=mangos

# race:class:number[:role], 100 Alliance and 100 Horde: every race and class. The role decides the talents at level 10.
# The first 100 (2026-12-19 and 20) chose their own; 6 or 7 of each class on each side.
BOTS=(
  human:warrior:2 human:paladin:3 human:rogue:1 human:priest:3 human:mage:3 human:warlock:3
  dwarf:warrior:2 dwarf:paladin:3 dwarf:hunter:3 dwarf:rogue:1 dwarf:priest:2
  night-elf:warrior:2 night-elf:hunter:3 night-elf:rogue:2 night-elf:priest:2 night-elf:druid:6
  gnome:warrior:1 gnome:rogue:2 gnome:mage:3 gnome:warlock:3
  orc:warrior:2 orc:hunter:2 orc:rogue:1 orc:shaman:2 orc:warlock:3
  undead:warrior:2 undead:rogue:3 undead:priest:4 undead:mage:3 undead:warlock:3
  tauren:warrior:2 tauren:hunter:2 tauren:shaman:2 tauren:druid:6
  troll:warrior:1 troll:hunter:2 troll:rogue:2 troll:priest:3 troll:shaman:2 troll:mage:3

  # 25 more on each side (2026-12-24). Alliance: 4 tanks, 6 healers, 15 for damage. Horde: 5, 6 and 14.
  human:warrior:1:tank dwarf:warrior:1:tank night-elf:warrior:1:tank gnome:warrior:1:tank
  human:paladin:1:healer dwarf:paladin:1:healer human:priest:1:healer dwarf:priest:1:healer night-elf:druid:2:healer
  dwarf:paladin:1:dps night-elf:priest:1:dps night-elf:druid:1:dps
  dwarf:hunter:2:dps night-elf:hunter:1:dps human:rogue:1:dps dwarf:rogue:1:dps gnome:rogue:1:dps
  human:mage:1:dps gnome:mage:2:dps human:warlock:1:dps gnome:warlock:2:dps
  orc:warrior:2:tank undead:warrior:1:tank tauren:warrior:1:tank troll:warrior:1:tank
  undead:priest:1:healer troll:priest:1:healer orc:shaman:1:healer tauren:shaman:1:healer tauren:druid:2:healer
  troll:shaman:1:dps tauren:druid:1:dps
  orc:hunter:2:dps troll:hunter:1:dps orc:rogue:1:dps undead:rogue:1:dps troll:rogue:1:dps
  undead:mage:1:dps troll:mage:2:dps orc:warlock:2:dps undead:warlock:1:dps

  # The trial of 2026-12-25: classes of the other side (sql/world/dwarf_shamans_undead_paladins.sql).
  dwarf:shaman:2:healer dwarf:shaman:3:dps
  undead:paladin:2:healer undead:paladin:3:dps
  # As many again (2026-12-26).
  dwarf:shaman:2:healer dwarf:shaman:3:dps
  undead:paladin:2:healer undead:paladin:3:dps

  # 15 more on each side, drawn at random; they choose their own talents (2026-12-26).
  night-elf:warrior:2 night-elf:druid:1 human:warrior:2 dwarf:paladin:1 human:priest:2 human:mage:3
  gnome:mage:1 human:paladin:1 dwarf:priest:1 dwarf:hunter:1
  troll:priest:2 troll:mage:1 tauren:druid:2 orc:warlock:2 undead:mage:1 orc:shaman:1
  troll:hunter:2 tauren:shaman:2 undead:warlock:1 undead:rogue:1
)

id() {
  case "$1" in
    human|warrior) echo 1 ;; orc|paladin) echo 2 ;; dwarf|hunter) echo 3 ;; night-elf|rogue) echo 4 ;;
    undead|priest) echo 5 ;; tauren) echo 6 ;; gnome|shaman) echo 7 ;; troll|mage) echo 8 ;;
    warlock) echo 9 ;; druid) echo 11 ;;
    *) echo "worldbots.sh: unknown race or class $1" >&2; return 1 ;;
  esac
}

count() {  # [condition on the characters c]
  "${SQL[@]}" -e "SELECT COUNT(*) FROM characters c JOIN classicrealmd.account a ON a.id = c.account WHERE a.username LIKE 'RNDBOT%' ${1:+AND $1}"
}

case "${1:-}" in
  --add)
    pgrep -x mangosd >/dev/null || "$REPO/singleplayer/server.sh" start ;;
  --delete-all)
    echo "deleting $(count) bots"
    "$REPO/singleplayer/server.sh" stop
    # mangosd deletes the bots and their accounts at startup when it finds this; 2 = guild members too.
    "${SQL[@]}" -e "INSERT INTO ai_playerbot_random_bots (owner, bot, time, validIn, event, value) VALUES (0, 0, UNIX_TIMESTAMP(), 1296000, 'bot_delete', 2)"
    "$REPO/singleplayer/server.sh" start
    left="$(count)"
    (( left == 0 )) || { echo "worldbots.sh: $left bots were not deleted" >&2; exit 1; } ;;
  *)
    sed -n '2,11s/^# \{0,1\}//p' "$0"; exit 1 ;;
esac

commands=()
wanted=0
entry=0
for bot in "${BOTS[@]}"; do
  IFS=: read -r race class number role <<< "$bot"
  # Entries of the same race and class add up.
  before=0
  for (( j = 0; j < entry; j++ )); do
    IFS=: read -r r c n _ <<< "${BOTS[j]}"
    [[ "$r:$c" != "$race:$class" ]] || before=$((before + n))
  done
  entry=$((entry + 1))
  wanted=$((wanted + number))
  have="$(count "c.race = $(id "$race") AND c.class = $(id "$class")")"
  for (( i = have > before ? have : before; i < before + number; i++ )); do
    commands+=("rndbot create race=$race class=$class level=1${role:+ role=$role}")
  done
done
if (( ${#commands[@]} > 0 )); then
  echo "making ${#commands[@]} bots"
  "$REPO/singleplayer/ra.py" "${commands[@]}"
fi

# The list of world bots is read once, at startup.
"$REPO/singleplayer/server.sh" restart
total="$(count)"
echo "world bots: $total"
(( total >= wanted )) || { echo "worldbots.sh: $((wanted - total)) bots were not made" >&2; exit 1; }
