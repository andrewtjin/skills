#!/bin/bash
# Usage, from any checkout of the repo: wt-prs.sh <out.tsv>, the PR of each worktree branch
PRIMARY=$(git worktree list --porcelain | awk '/^worktree /{print substr($0,10); exit}')
OUT=$(realpath -m -- "$1")
cd "$PRIMARY" || exit 1
printf 'branch\tpr\tstate\tprhead\tmerged_at\n' > "$OUT"
git worktree list --porcelain | awk '/^branch /{print substr($0,19)}' | sort -u | while read -r br; do
  [ -z "$br" ] && continue
  # A merged PR outranks an open one, which outranks a closed one.
  j=$(gh pr list --head "$br" --state all --limit 5 --json number,state,headRefOid,mergedAt --jq \
    'sort_by({MERGED:0,OPEN:1,CLOSED:2}[.state]) | .[0] // empty
     | [.number, .state, .headRefOid[0:10], (.mergedAt // "")[0:10]] | @tsv' 2>/dev/null)
  if [ -n "$j" ]; then printf '%s\t%s\n' "$br" "$j"; else printf '%s\t-\tNOPR\t-\t-\n' "$br"; fi >> "$OUT"
done
echo "DONE $(wc -l < "$OUT") rows"
