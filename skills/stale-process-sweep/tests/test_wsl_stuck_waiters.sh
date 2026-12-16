#!/bin/bash
# Run inside Linux or WSL; starts its own throwaway loops and only ever passes their PIDs to the script.
script=$(cd "$(dirname "$0")/../scripts" && pwd)/wsl-stuck-waiters.sh
tag=swt$$
done_file=/tmp/$tag.done
failed=0
declare -A pid
check() {
  local what=$1; shift
  if "$@"; then echo "ok   $what"; else echo "FAIL $what"; failed=1; fi
}
start() { local name=$1; shift; "$@" >/dev/null 2>&1 & pid[$name]=$!; }
cleanup() {
  for p in "${pid[@]}"; do pkill -P "$p" 2>/dev/null; kill "$p" 2>/dev/null; done
  rm -f "$done_file"
}
trap cleanup EXIT

start job_live bash -c 'exec -a "$0" sleep 120' "$tag-live"
start job_bracket bash -c 'exec -a "$0" sleep 120' "$tag-bracket"
start stuck_while bash -c "while pgrep -f $tag-gone >/dev/null; do sleep 1; done; echo finished"
start stuck_until bash -c "until [ -e /dev/null ] && ! pgrep -f \"$tag-never\" >/dev/null; do sleep 1; done"
start stuck_lines bash -c "while pgrep -f '$tag-lines' > /dev/null 2>&1
do
  sleep 1
done"
start waits_live bash -c "while pgrep -f $tag-live >/dev/null; do sleep 1; done; echo finished"
start waits_bracket bash -c "while pgrep -f '[s]${tag#s}-bracket' >/dev/null; do sleep 1; done; echo finished"
start has_way_out bash -c "while pgrep -f $tag-exit >/dev/null && [ ! -e $done_file ]; do sleep 1; done"
start until_or bash -c "until ! pgrep -f $tag-or >/dev/null && [ -e /dev/null ] || [ -e $done_file ]; do sleep 1; done"
start stuck_twin bash -c "while pgrep -f $tag-twin >/dev/null; do sleep 1; done"
start other_pgrep bash -c 'printf pgrep > /proc/self/comm; read -t 120 <> <(:)' "pgrep -f $tag-twin"
sleep 2

listed() { grep -q "^${pid[$1]}	" <<<"$out"; }
not_listed() { ! listed "$1"; }
alive() { kill -0 "${pid[$1]}" 2>/dev/null; }
dead() { ! alive "$1"; }

out=$(bash "$script")
for name in stuck_while stuck_until stuck_lines stuck_twin; do check "lists $name" listed "$name"; done
for name in waits_live waits_bracket has_way_out until_or job_live; do check "leaves $name out" not_listed "$name"; done

bash "$script" "${pid[stuck_while]}" "${pid[stuck_until]}" "${pid[stuck_lines]}" "${pid[waits_live]}" "${pid[job_live]}" >/dev/null
sleep 2
for name in stuck_while stuck_until stuck_lines; do check "stops $name" dead "$name"; done
for name in waits_live job_live has_way_out; do check "keeps $name alive" alive "$name"; done

exit $failed
