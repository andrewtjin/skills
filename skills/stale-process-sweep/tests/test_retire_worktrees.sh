#!/bin/bash
# Run in Git Bash on Windows; builds throwaway repos in a temp dir.
script=$(cd "$(dirname "$0")/../scripts" && pwd)/retire-worktrees.sh
root=$(cygpath -m "$(mktemp -d)")
failed=0
check() {
  local what=$1; shift
  if "$@"; then echo "ok   $what"; else echo "FAIL $what"; failed=1; fi
}

export GIT_AUTHOR_NAME=t GIT_AUTHOR_EMAIL=t@example.com GIT_COMMITTER_NAME=t GIT_COMMITTER_EMAIL=t@example.com
g() { git -c init.templateDir= -c core.hooksPath=/dev/null "$@"; }
g init -q --bare -b main "$root/origin.git"
g clone -q "$root/origin.git" "$root/main" 2>/dev/null
cd "$root/main" || exit 1
echo a > a; g add a; g commit -qm a; g push -q origin main

for name in spaced blocked unmerged dirty pushed deleted; do
  g worktree add -q "$root/$name" -b "$name"
done
echo keep > "$root/spaced/my notes.txt"
echo keep > "$root/blocked/notes.txt"
echo change >> "$root/dirty/a"
for name in unmerged pushed deleted; do
  (cd "$root/$name" && echo "$name" > "$name" && g add "$name" && g commit -qm "$name")
done
g push -q origin pushed deleted
g -C "$root/origin.git" branch -q -D deleted

mkdir "$root/outside"; echo keep > "$root/outside/sentinel"
mkdir -p .git/info; echo link >> .git/info/exclude
cmd //c mklink //J "$(cygpath -w "$root/main/link")" "$(cygpath -w "$root/outside")" >/dev/null

mkdir "$root/salvage"
echo "not a directory" > "$root/salvage/blocked"
printf '%s\n' "$(cygpath -u "$root/main")" "$root"/{spaced,blocked,unmerged,dirty,pushed,deleted} > "$root/list"
bash "$script" "$root/list" "$root/salvage" "$root/log" >/dev/null 2>&1

check "a merged worktree is removed" test ! -e "$root/spaced"
check "an untracked file with a space in its name is salvaged" test -f "$root/salvage/spaced/my notes.txt"
check "a worktree whose file cannot be salvaged is kept" test -f "$root/blocked/notes.txt"
check "an unmerged, unpushed worktree is kept" test -d "$root/unmerged"
check "a worktree with tracked changes is kept" test -d "$root/dirty"
check "a pushed branch still on the remote is removed" test ! -e "$root/pushed"
check "a branch deleted on the remote is kept" test -d "$root/deleted"
check "the primary checkout keeps its junction" test -e "$root/main/link/sentinel"
check "a junction target keeps its files" test -f "$root/outside/sentinel"

cd / && cmd //c rmdir "$(cygpath -w "$root/main/link")" >/dev/null 2>&1
[ $failed = 0 ] && rm -rf "$root" || echo "left for inspection: $root"
exit $failed
