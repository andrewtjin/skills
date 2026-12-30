#!/bin/bash
# Usage, from any checkout of the repo: wt-classify.sh <out.tsv>, one row per linked worktree
PRIMARY=$(git worktree list --porcelain | awk '/^worktree /{print substr($0,10); exit}')
OUT=$(realpath -m -- "$1")
cd "$PRIMARY" || exit 1
git fetch origin --prune --quiet 2>/dev/null
MAIN=$(git rev-parse origin/main)
printf 'path\tbranch\thead\tin_main\tdirty_n\tdirty_sample\tremote\tahead\tlast_commit\n' > "$OUT"
git worktree list --porcelain | awk '/^worktree /{print substr($0,10)}' | while read -r p; do
  [ "$p" = "$PRIMARY" ] && continue
  if [ ! -d "$p" ]; then
    printf '%s\tMISSING\t-\t-\t-\t-\t-\t-\t-\n' "$p" >> "$OUT"; continue
  fi
  br=$(git -C "$p" branch --show-current 2>/dev/null); [ -z "$br" ] && br="(detached)"
  head=$(git -C "$p" rev-parse --short HEAD 2>/dev/null)
  if git merge-base --is-ancestor "$head" "$MAIN" 2>/dev/null; then in_main=yes; else in_main=no; fi
  dirty=$(git -C "$p" status --porcelain 2>/dev/null)
  dirty_n=$(printf '%s' "$dirty" | grep -c . )
  dirty_sample=$(printf '%s' "$dirty" | head -4 | tr '\n' '|' | tr '\t' ' ')
  if [ "$br" != "(detached)" ] && git rev-parse --verify -q "origin/$br" >/dev/null 2>&1; then
    remote=yes; ahead=$(git rev-list --count "origin/$br..$head" 2>/dev/null)
  else
    remote=no; ahead=$(git rev-list --count "$MAIN..$head" 2>/dev/null)
  fi
  last=$(git -C "$p" log -1 --format=%cs 2>/dev/null)
  printf '%s\t%s\t%s\t%s\t%s\t%s\t%s\t%s\t%s\n' "$p" "$br" "$head" "$in_main" "$dirty_n" "$dirty_sample" "$remote" "$ahead" "$last" >> "$OUT"
done
echo "DONE $(wc -l < "$OUT") rows"
