#!/usr/bin/env bash
# Extract the server's data from a 1.12.1 client into <root>/server/data.
#
# Stages, each skipped when it already finished (a .done-<stage> marker), about 6 minutes in all
# on an M3 Pro:
#   maps    ad: dbc/, maps/, Cameras/                         about 1 min
#   vmaps   vmap_extractor + vmap_assembler: Buildings/, vmaps/  under 1 min
#   roads   ad_roads: roads/, where the ground is road, for the mmaps  under 1 min
#           (the textures in singleplayer/roads.txt, and the patrol routes of friendly creatures
#           when the world database is installed: singleplayer/road-patrols.py)
#   mmaps   MoveMapGen: mmaps/ (required: playerbots need pathfinding)  about 4 min
#
# Usage: WOW_DATA=/path/to/WoW/Data singleplayer/extract.sh [--force | --redo <stage>...]
#   WOW_DATA  the client's Data folder (the same variable benilla reads). Only read, never changed.
#   --force   redo every stage.
#   --redo    redo the stages named, e.g. --redo roads mmaps after changing roads.txt (stop the server first).
# Environment: THREADS overrides the mmap thread count (default: all cores).
set -euo pipefail

REPO="$(cd "$(dirname "$0")/.." && pwd)"
ROOT="${WOW_CLASSIC_ROOT:-$(dirname "$REPO")}"
TOOLS="$ROOT/server/bin/tools"
OUT="$ROOT/server/data"
THREADS="${THREADS:-$(sysctl -n hw.ncpu)}"

die() { echo "extract.sh: $*" >&2; exit 1; }

[[ -n "${WOW_DATA:-}" ]] || die "set WOW_DATA to the client's Data folder"
DATA="$(cd "$WOW_DATA" 2>/dev/null && pwd)" || die "no folder at WOW_DATA=$WOW_DATA"
ls "$DATA"/*.MPQ >/dev/null 2>&1 || die "no MPQ files in $DATA"
for t in ad ad_roads vmap_extractor vmap_assembler MoveMapGen; do
  [[ -x "$TOOLS/$t" ]] || die "missing $TOOLS/$t; run singleplayer/build.sh first"
done
MMAP_CONFIG="$REPO/contrib/extractor_scripts/config.json"
[[ -f "$MMAP_CONFIG" ]] || die "missing $MMAP_CONFIG"

if [[ "${1:-}" == --force ]]; then
  rm -f "$OUT"/.done-*
elif [[ "${1:-}" == --redo ]]; then
  shift
  for s in "$@"; do rm -f "$OUT/.done-$s"; done
fi
mkdir -p "$OUT" "$ROOT/server/logs"
LOGS="$ROOT/server/logs"

stage() {  # stage <name> <description> <command...>
  local name="$1" what="$2"; shift 2
  if [[ -f "$OUT/.done-$name" ]]; then
    echo "$name: already done, skipping"
    return
  fi
  echo "$name: $what (log: $LOGS/extract-$name.log)"
  local start=$SECONDS
  if ! "$@" > "$LOGS/extract-$name.log" 2>&1; then
    tail -5 "$LOGS/extract-$name.log" >&2
    die "$name failed"
  fi
  touch "$OUT/.done-$name"
  echo "$name: done in $(( SECONDS - start )) s"
}

# The tools write relative to the current folder in places, so run them from the output folder.
cd "$OUT"
stage maps "dbc, cameras and maps" \
  "$TOOLS/ad" -i "$(dirname "$DATA")" -o "$OUT"
stage vmaps "buildings and line of sight" \
  sh -c '"$1/vmap_extractor" -d "$2" -o "$3" && mkdir -p "$3/vmaps" && "$1/vmap_assembler" "$3/Buildings" "$3/vmaps"' \
  _ "$TOOLS" "$DATA" "$OUT"
roads() {
  local patrols=""
  if python3 "$REPO/singleplayer/road-patrols.py" "$OUT/dbc" > "$OUT/road-patrols.txt"; then
    patrols="$OUT/road-patrols.txt"
  else
    echo "no world database: roads from textures only"
  fi
  rm -rf "$OUT/roads"
  "$TOOLS/ad_roads" "$(dirname "$DATA")" extract "$REPO/singleplayer/roads.txt" "$OUT/roads" $patrols
}
stage roads "where the ground is road" roads
# MoveMapGen skips every tile whose file is there already, so a rebuild starts from an empty folder.
mmaps() {
  rm -f "$OUT/.travel-paths-current"   # the next server start works the bots' travel paths out again
  rm -rf "$OUT/mmaps"
  mkdir -p "$OUT/mmaps"
  "$TOOLS/MoveMapGen" --silent --configInputPath "$MMAP_CONFIG" --offMeshInput "$TOOLS/offmesh.txt" \
    --workdir "$OUT/" --buildGameObjects --threads "$THREADS"
}
stage mmaps "navigation meshes with $THREADS threads" mmaps

echo "Data ready in $OUT: $(ls "$OUT"/dbc | wc -l | tr -d ' ') dbc, $(ls "$OUT"/maps | wc -l | tr -d ' ') map tiles, $(ls "$OUT"/vmaps | wc -l | tr -d ' ') vmap files, $(ls "$OUT"/mmaps | wc -l | tr -d ' ') mmap files"
