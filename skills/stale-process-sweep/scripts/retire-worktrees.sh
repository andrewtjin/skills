#!/bin/bash
# Usage, from any checkout of the repo: retire-worktrees.sh <list-file> <salvage-dir> <log> (absolute paths)
PRIMARY=$(git worktree list --porcelain | awk '/^worktree /{print substr($0,10); exit}')
LIST="$1"; SALV="$2"; LOG="$3"
# Untracked paths matching this are deleted without a salvage copy.
LITTER="${LITTER:-(^|/)(__pycache__|\.mypy_cache)/$|\.log$}"
cd "$PRIMARY" || exit 1
# Pruning stops a branch deleted on the remote from still counting as pushed.
git fetch origin --prune --quiet || { echo "cannot fetch origin" >&2; exit 1; }
MAIN=$(git rev-parse --verify -q origin/main) || { echo "no origin/main" >&2; exit 1; }
status=$(mktemp) || exit 1
trap 'rm -f "$status"' EXIT
ok=0; fail=0
while read -r wt; do
  [ -z "$wt" ] && continue
  name=${wt##*/}
  if [ ! -d "$wt" ]; then echo "SKIP $name: missing" >> "$LOG"; continue; fi
  # Only a linked worktree has a .git file; the primary checkout has a directory.
  if [ ! -f "$wt/.git" ]; then echo "SKIP $name: not a linked worktree" >> "$LOG"; fail=$((fail+1)); continue; fi
  br=$(git -C "$wt" branch --show-current 2>/dev/null)
  head=$(git -C "$wt" rev-parse HEAD 2>/dev/null)
  if git merge-base --is-ancestor "$head" "$MAIN" 2>/dev/null; then
    contain=main
  elif [ -n "$br" ] && [ "$(git rev-parse -q --verify "origin/$br" 2>/dev/null)" = "$head" ]; then
    contain=origin-branch
  else
    echo "SKIP $name: head $head not contained" >> "$LOG"; fail=$((fail+1)); continue
  fi
  # NUL-separated, because the line format quotes names that contain spaces.
  if ! git -C "$wt" status --porcelain -z --untracked-files=normal > "$status"; then
    echo "SKIP $name: git status failed" >> "$LOG"; fail=$((fail+1)); continue
  fi
  if tr '\0' '\n' < "$status" | grep -qv '^??'; then
    echo "SKIP $name: tracked modifications" >> "$LOG"; fail=$((fail+1)); continue
  fi
  salvaged=yes
  while IFS= read -r -d '' entry; do
    f=${entry#'?? '}
    [[ $f =~ $LITTER ]] && continue
    dest="$SALV/$name/$f"
    if [ -e "$dest" ] || ! { mkdir -p "$(dirname "$dest")" && cp -r "$wt/$f" "$dest"; } 2>>"$LOG"; then
      salvaged=no; break
    fi
    echo "SALVAGED $name: $f" >> "$LOG"
  done < "$status"
  if [ $salvaged = no ]; then
    echo "SKIP $name: cannot salvage $f" >> "$LOG"; fail=$((fail+1)); continue
  fi
  find "$wt" -maxdepth 6 -type l 2>/dev/null | while read -r l; do
    if [ -d "$l" ]; then
      cmd //c rmdir "$(cygpath -w "$l")" >/dev/null 2>&1 && echo "UNLINKED $name: ${l#$wt/}" >> "$LOG" || echo "UNLINK-FAIL $name: $l" >> "$LOG"
    else
      rm -f "$l" && echo "UNLINKED-FILE $name: ${l#$wt/}" >> "$LOG"
    fi
  done
  if find "$wt" -maxdepth 6 -type l 2>/dev/null | grep -q .; then
    echo "SKIP $name: links remain" >> "$LOG"; fail=$((fail+1)); continue
  fi
  if git worktree remove --force "$wt" >>"$LOG" 2>&1; then
    echo "REMOVED $name ($contain, $head, branch=${br:-detached})" >> "$LOG"; ok=$((ok+1))
    if [ -n "$br" ] && [ "$br" != "main" ]; then
      git branch -D "$br" >>"$LOG" 2>&1 && echo "BRANCH-DELETED $br" >> "$LOG"
    fi
  else
    echo "REMOVE-FAIL $name" >> "$LOG"; fail=$((fail+1))
  fi
done < "$LIST"
git worktree prune >> "$LOG" 2>&1
echo "DONE ok=$ok fail=$fail"
