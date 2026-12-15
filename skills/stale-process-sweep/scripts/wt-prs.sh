#!/bin/bash
# Usage, from any checkout of the repo: wt-prs.sh <out.tsv> (absolute path), the PR of each worktree branch
PRIMARY=$(git worktree list --porcelain | awk '/^worktree /{print substr($0,10); exit}')
OUT="$1"
cd "$PRIMARY" || exit 1
printf 'branch\tpr\tstate\tprhead\tmerged_at\n' > "$OUT"
git worktree list --porcelain | awk '/^branch /{print substr($0,19)}' | sort -u | while read -r br; do
  [ -z "$br" ] && continue
  j=$(gh pr list --head "$br" --state all --limit 5 --json number,state,headRefOid,mergedAt 2>/dev/null)
  if [ -z "$j" ] || [ "$j" = "[]" ]; then
    printf '%s\t-\tNOPR\t-\t-\n' "$br" >> "$OUT"; continue
  fi
  # A merged PR outranks an open one, which outranks a closed one.
  printf '%s' "$j" | python -c '
import json,sys
br=sys.argv[1]
rows=json.load(sys.stdin)
order={"MERGED":0,"OPEN":1,"CLOSED":2}
rows.sort(key=lambda r: order.get(r["state"],9))
r=rows[0]
print("%s\t%s\t%s\t%s\t%s" % (br, r["number"], r["state"], (r.get("headRefOid") or "")[:10], (r.get("mergedAt") or "")[:10]))
' "$br" >> "$OUT"
done
echo "DONE $(wc -l < "$OUT") rows"
