#!/usr/bin/env bash
# Generate the server's config files: upstream's <name>.conf.dist with our overrides applied.
#
# For each <root>/server/etc/<name>.conf.dist (installed by build.sh) it writes <name>.conf from
#   1. the .dist file,
#   2. singleplayer/config/<name>.conf    our defaults, committed,
#   3. <root>/server/etc/<name>.local.conf your own changes, optional, never committed.
# A later layer wins. A key that the .dist file only has commented out ("# Key = default") is added at
# the end. A key it does not have at all is an error, so an upstream rename cannot silently drop a setting.
#
# The servers import each <name>.conf into <name>.db when they start and rename it <name>.conf.old. The files here stay
# the source: every import replaces all the settings, so a change with "config set" or --set lasts until the next start.
#
# Usage: singleplayer/configure.sh
# The generated .conf files are overwritten every run: change settings in a .local.conf.
set -euo pipefail

REPO="$(cd "$(dirname "$0")/.." && pwd)"
ROOT="${WOW_CLASSIC_ROOT:-$(dirname "$REPO")}"
ETC="$ROOT/server/etc"
OURS="$REPO/singleplayer/config"

shopt -s nullglob
dists=("$ETC"/*.conf.dist)
(( ${#dists[@]} > 0 )) || { echo "configure.sh: no .conf.dist files in $ETC; run build.sh first" >&2; exit 1; }

# apply <dist> <out> <override files...>: replaces "Key = value" lines, fails on unknown keys.
apply() {
  local dist="$1" out="$2"; shift 2
  awk '

    FILENAME != ARGV[ARGC - 1] {            # override files: collect Key = value
      if ($0 ~ /^[[:space:]]*(#|$)/) next
      eq = index($0, "=")
      if (eq == 0) { printf "configure.sh: %s:%d: not a Key = value line\n", FILENAME, FNR > "/dev/stderr"; bad = 1; next }
      key = substr($0, 1, eq - 1); gsub(/[[:space:]]/, "", key)
      val = substr($0, eq + 1); sub(/^[[:space:]]+/, "", val); sub(/[[:space:]]+$/, "", val)
      over[key] = val; from[key] = FILENAME
      next
    }
    {                                       # the .dist file
      eq = index($0, "=")
      if ($0 !~ /^[[:space:]]*#/ && eq > 0) {
        key = substr($0, 1, eq - 1); gsub(/[[:space:]]/, "", key)
        if (key in over) { print key " = " over[key]; used[key] = 1; next }
      }
      if (match($0, /^[[:space:]]*#[[:space:]]*[A-Za-z0-9_.]+[[:space:]]*=/)) {  # "# Key = default"
        key = substr($0, 1, eq - 1); gsub(/[#[:space:]]/, "", key); optional[key] = 1
      }
      print
    }
    END {
      # A spec may have a talent build for any level: the .dist file has only some.
      for (k in over) if (k ~ /^AiPlayerbot\.PremadeSpecLink\.[0-9]+\.[0-9]+\.[0-9]+$/) optional[k] = 1
      for (k in over) if (!(k in used) && k in optional) { print k " = " over[k]; used[k] = 1 }
      for (k in over) if (!(k in used)) {
        printf "configure.sh: %s sets %s, which %s does not have\n", from[k], k, ARGV[ARGC - 1] > "/dev/stderr"; bad = 1
      }
      exit bad
    }
  ' "$@" "$dist" > "$out.tmp" && mv "$out.tmp" "$out" || { rm -f "$out.tmp"; return 1; }
}

status=0
for dist in "${dists[@]}"; do
  name="$(basename "$dist" .conf.dist)"
  layers=()
  [[ -f "$OURS/$name.conf" ]] && layers+=("$OURS/$name.conf")
  [[ -f "$ETC/$name.local.conf" ]] && layers+=("$ETC/$name.local.conf")
  rm -f "$ETC/$name.conf.old"*  # the file generated for an earlier start; the servers would keep one of each
  if apply "$dist" "$ETC/$name.conf" ${layers[@]+"${layers[@]}"}; then
    echo "$name.conf: ${#layers[@]} override file(s)"
  else
    status=1
  fi
done

# An override file of ours with no matching .dist is a mistake too.
for f in "$OURS"/*.conf; do
  [[ -f "$ETC/$(basename "$f").dist" ]] || { echo "configure.sh: $f has no $(basename "$f").dist in $ETC" >&2; status=1; }
done
exit $status
