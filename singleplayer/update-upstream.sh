#!/usr/bin/env bash
# Take in upstream's latest work for all four forks.
#
# For each of mangos-classic, playerbots, classic-db and benilla:
#   1. fetch upstream,
#   2. fast-forward the default branch (master; main in benilla) to upstream's: it mirrors upstream,
#   3. merge it into singleplayer, our branch.
# A merge conflict stops the script with that repo mid-merge: resolve it (or git merge --abort)
# and run the script again. Nothing is pushed.
#
# Usage: singleplayer/update-upstream.sh [--dry-run]
#   --dry-run   fetch and show what would come in, change nothing
# Afterwards, as the summary says: build.sh, db.sh update when SQL changed, a benilla build when
# benilla changed, a test, and then the push.
set -euo pipefail

REPO="$(cd "$(dirname "$0")/.." && pwd)"
ROOT="${WOW_CLASSIC_ROOT:-$(dirname "$REPO")}"
DRY=no
[[ "${1:-}" == --dry-run ]] && DRY=yes

# name default-branch sql-paths (where a change means the databases need db.sh update)
FORKS=(
  "mangos-classic master sql/"
  "playerbots master sql/"
  "classic-db master Full_DB/ Updates/ ACID/ Instances/"
  "benilla main -"
)

die() { echo "update-upstream.sh: $*" >&2; exit 1; }

# Check everything before changing anything.
for entry in "${FORKS[@]}"; do
  read -r name _ <<<"$entry"
  dir="$ROOT/$name"
  [[ -d "$dir/.git" ]] || die "no checkout at $dir"
  git -C "$dir" remote get-url upstream >/dev/null 2>&1 || die "$name has no upstream remote"
  [[ "$(git -C "$dir" branch --show-current)" == singleplayer ]] || die "$name is not on the singleplayer branch"
  [[ ! -f "$dir/.git/MERGE_HEAD" ]] || die "$name is in the middle of a merge: finish it (commit) or git merge --abort"
  [[ -z "$(git -C "$dir" status --porcelain --untracked-files=no)" ]] || die "$name has uncommitted changes"
done

needs_db=no needs_build=no needs_client=no pushes=()
for entry in "${FORKS[@]}"; do
  read -r name branch sqlpaths <<<"$entry"
  dir="$ROOT/$name"
  git -C "$dir" fetch -q upstream
  old="$(git -C "$dir" rev-parse "$branch")"
  new="$(git -C "$dir" rev-parse "upstream/$branch")"
  incoming="$(git -C "$dir" rev-list --count "$old..$new")"
  echo "== $name: $incoming new upstream commit(s)"
  if [[ "$incoming" == 0 ]]; then
    git -C "$dir" merge-base --is-ancestor "$branch" singleplayer || echo "   (singleplayer does not contain $branch yet)"
    continue
  fi
  git -C "$dir" log --format='   %h %cs %s' "$old..$new" | head -15
  (( incoming > 15 )) && echo "   ... and $(( incoming - 15 )) more"
  git -C "$dir" merge-base --is-ancestor "$old" "$new" \
    || die "$name: local $branch has commits upstream does not; it should only mirror upstream"

  if [[ "$sqlpaths" != - ]]; then
    # shellcheck disable=SC2086
    sql="$(git -C "$dir" diff --name-only "$old" "$new" -- $sqlpaths)"
    if [[ -n "$sql" ]]; then
      needs_db=yes
      echo "   SQL changed:"; sed 's/^/     /' <<<"$sql" | head -20
      [[ "$name" == playerbots ]] && grep -q '^sql/characters/' <<<"$sql" \
        && echo "   NOTE: playerbots character SQL changed; db.sh update does not apply it, check by hand"
    fi
  fi
  case "$name" in benilla) needs_client=yes ;; classic-db) ;; *) needs_build=yes ;; esac

  [[ "$DRY" == yes ]] && continue
  git -C "$dir" fetch -q upstream "$branch:$branch"   # fast-forward only
  if ! git -C "$dir" merge --no-edit "$branch"; then
    echo
    git -C "$dir" status --short | grep -E '^(UU|AA|DU|UD) ' | sed 's/^/   conflict: /' || true
    die "$name: merge conflict in $dir. Resolve and commit (or git merge --abort), then run again."
  fi
  pushes+=("git -C $dir push origin $branch singleplayer")
done

echo
if [[ "$DRY" == yes ]]; then
  echo "Dry run: nothing changed."
  exit 0
fi
if (( ${#pushes[@]} == 0 )); then
  echo "Everything is up to date."
  exit 0
fi
echo "Merged. Next:"
n=1
echo "  $((n++)). singleplayer/server.sh stop"
[[ "$needs_build" == yes ]] && echo "  $((n++)). singleplayer/build.sh"
[[ "$needs_db" == yes ]] && echo "  $((n++)). singleplayer/db.sh update"
[[ "$needs_client" == yes ]] && echo "  $((n++)). (cd $ROOT/benilla && cargo build --release -p benilla)"
echo "  $((n++)). singleplayer/server.sh start, then a benilla login"
echo "  $((n++)). push when it works:"
printf '       %s\n' "${pushes[@]}"
