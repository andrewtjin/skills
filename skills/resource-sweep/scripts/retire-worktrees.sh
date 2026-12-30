#!/bin/bash
# Usage, from any checkout of the repo: retire-worktrees.sh <list-file> <salvage-dir> <log>
PRIMARY=$(git worktree list --porcelain | awk '/^worktree /{print substr($0,10); exit}')
LIST=$(realpath -m -- "$1"); SALV=$(realpath -m -- "$2"); LOG=$(realpath -m -- "$3")
# Untracked paths matching this are deleted without a salvage copy.
LITTER="${LITTER:-(^|/)(__pycache__|\.mypy_cache)/$|\.log$}"
cd "$PRIMARY" || exit 1
# Pruning stops a branch deleted on the remote from still counting as pushed.
git fetch origin --prune --quiet || { echo "cannot fetch origin" >&2; exit 1; }
MAIN=$(git rev-parse --verify -q origin/main) || { echo "no origin/main" >&2; exit 1; }
COMMON=$(git rev-parse --path-format=absolute --git-common-dir)
status=$(mktemp) || exit 1
trap 'rm -f "$status"' EXIT
ok=0; fail=0
keep() { echo "SKIP $name: $1" >> "$LOG"; fail=$((fail+1)); }
while read -r wt; do
  [ -z "$wt" ] && continue
  name=${wt##*/}
  if [ ! -d "$wt" ]; then echo "SKIP $name: missing" >> "$LOG"; continue; fi
  gitdir=$(git -C "$wt" rev-parse --absolute-git-dir 2>/dev/null)
  if [ ! -f "$wt/.git" ] || [ ! "$gitdir/../.." -ef "$COMMON" ]; then keep "not a linked worktree of this repo"; continue; fi
  if [ -f "$gitdir/locked" ]; then keep "locked"; continue; fi
  # A submodule's commits live inside the worktree's git dir and go with it.
  if [ -d "$gitdir/modules" ] || git -C "$wt" ls-files -s | grep -q '^160000'; then keep "has submodules"; continue; fi
  br=$(git -C "$wt" branch --show-current 2>/dev/null)
  if ! head=$(git -C "$wt" rev-parse --verify -q HEAD); then keep "no commit"; continue; fi
  if git merge-base --is-ancestor "$head" "$MAIN" 2>/dev/null; then
    contain=main
  elif [ -n "$br" ] && [ "$(git rev-parse -q --verify "origin/$br" 2>/dev/null)" = "$head" ]; then
    contain=origin-branch
  else
    keep "head $head not contained"; continue
  fi
  # Edits to skip-worktree and assume-unchanged files never show in git status.
  if git -C "$wt" ls-files -v | grep -q '^[a-zS]'; then keep "files hidden from git status"; continue; fi
  # A clean filter can drop content that exists only in the working copy, yet status stays clean; LFS drops nothing.
  if git -C "$wt" ls-files -z | git -C "$wt" check-attr -z --stdin filter | tr '\0' '\n' | awk 'NR%3==0' |
    grep -qvE '^(unspecified|unset|lfs)$'; then keep "files pass through a git filter"; continue; fi
  # NUL-separated, because the line format quotes names that contain spaces.
  if ! git -C "$wt" status --porcelain -z --untracked-files=normal > "$status"; then keep "git status failed"; continue; fi
  if tr '\0' '\n' < "$status" | grep -qv '^??'; then keep "tracked modifications"; continue; fi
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
  if [ $salvaged = no ]; then keep "cannot salvage $f"; continue; fi
  find "$wt" -maxdepth 6 -type l 2>/dev/null | while read -r l; do
    if [ -d "$l" ]; then
      cmd //c rmdir "$(cygpath -w "$l")" >/dev/null 2>&1 && echo "UNLINKED $name: ${l#$wt/}" >> "$LOG" || echo "UNLINK-FAIL $name: $l" >> "$LOG"
    else
      rm -f "$l" && echo "UNLINKED-FILE $name: ${l#$wt/}" >> "$LOG"
    fi
  done
  if find "$wt" -maxdepth 6 -type l 2>/dev/null | grep -q .; then keep "links remain"; continue; fi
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
