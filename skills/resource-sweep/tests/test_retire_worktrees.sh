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

for name in hidden assumed locked; do
  g worktree add -q "$root/$name" -b "$name"
done
g -C "$root/hidden" update-index --skip-worktree a
g -C "$root/assumed" update-index --assume-unchanged a
echo "local edit" >> "$root/hidden/a"
echo "local edit" >> "$root/assumed/a"

g worktree lock "$root/locked"
g clone -q "$root/origin.git" "$root/other" 2>/dev/null
g -C "$root/other" worktree add -q "$root/foreign" pushed 2>/dev/null
mkdir -p "$root/other/.git/info"
echo link >> "$root/other/.git/info/exclude"
for name in locked foreign; do
  cmd //c mklink //J "$(cygpath -w "$root/$name/link")" "$(cygpath -w "$root/outside")" >/dev/null
done

g worktree add -q "$root/sub" -b sub
g -C "$root/sub" -c protocol.file.allow=always submodule add -q "$root/origin.git" lib 2>/dev/null
g -C "$root/sub" commit -qm sub
g -C "$root/sub" push -q origin sub
g config submodule.lib.ignore dirty
echo "local edit" >> "$root/sub/lib/a"

g worktree add -q --orphan -b unborn "$root/unborn"

g config filter.strip.clean "sed '/^OUT:/d'"
g config filter.strip.smudge cat
g worktree add -q "$root/filtered" -b filtered
(cd "$root/filtered" && echo '*.ipynb filter=strip' > .gitattributes && echo code > nb.ipynb && g add -A && g commit -qm nb)
g push -q origin filtered
echo "OUT: three hour run" >> "$root/filtered/nb.ipynb"
g -C "$root/filtered" add -A

for key in process clean smudge; do g config "filter.lfs.$key" ""; done
g config filter.lfs.required false
g worktree add -q "$root/lfs" -b lfs
(cd "$root/lfs" && echo '*.bin filter=lfs' > .gitattributes && echo data > x.bin && g add -A && g commit -qm lfs)
g push -q origin lfs

mkdir "$root/salvage"
echo "not a directory" > "$root/salvage/blocked"
printf '%s\n' "$(cygpath -u "$root/main")" "$root"/{spaced,blocked,unmerged,dirty,pushed,deleted,hidden,assumed,locked,foreign,sub,unborn,filtered,lfs} > "$root/list"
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
check "a skip-worktree edit is kept" grep -q "local edit" "$root/hidden/a"
check "an assume-unchanged edit is kept" grep -q "local edit" "$root/assumed/a"
check "a locked worktree keeps its junction" test -e "$root/locked/link/sentinel"
check "another clone's worktree keeps its junction" test -e "$root/foreign/link/sentinel"
check "uncommitted work in an ignored-dirty submodule is kept" grep -q "local edit" "$root/sub/lib/a"
check "a worktree with no commits is kept" test -d "$root/unborn"
check "content a clean filter drops is kept" grep -q "three hour run" "$root/filtered/nb.ipynb"
check "a worktree using the LFS filter is removed" test ! -e "$root/lfs"

g worktree add -q "$root/relative" -b relative
cd "$root/dirty" || exit 1
printf '%s\n' "$root/relative" > list2
bash "$script" list2 salvage2 log2 >/dev/null 2>&1
check "relative arguments are read from where you run it" test ! -e "$root/relative"
check "a relative log lands where you run it" test -f "$root/dirty/log2"
for s in classify prs; do
  bash "${script%/*}/wt-$s.sh" "$s.tsv" >/dev/null 2>&1
  check "a relative wt-$s report lands where you run it" test -f "$root/dirty/$s.tsv"
done

cd / && for name in main locked foreign; do cmd //c rmdir "$(cygpath -w "$root/$name/link")" >/dev/null 2>&1; done
[ $failed = 0 ] && rm -rf "$root" || echo "left for inspection: $root"
exit $failed
