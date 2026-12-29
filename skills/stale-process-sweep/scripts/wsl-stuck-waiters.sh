#!/bin/bash
# Usage, inside Linux or WSL:
#   wsl-stuck-waiters.sh          lists "pid <tab> age_seconds <tab> pattern" for wait loops that can never end
#   wsl-stuck-waiters.sh PID...   TERMs those of the given PIDs that are still stuck
# `bash -c "while pgrep -f X; ..."` holds X in its own command line, so its pgrep always finds itself.

ARG="(\"[^\"]*\"|'[^']*'|[^ ;&|<>]+)"
PGREP="pgrep[[:space:]]+-[a-z]*f[a-z]*[[:space:]]+(--[[:space:]]+)?$ARG"
REDIRECTS="([[:space:]]*[0-9&]?>&?[[:space:]]*[^ ;&|]+)*[[:space:]]*"

cmdline() { tr '\0\n' ' ;' 2>/dev/null < "/proc/$1/cmdline"; }

# Prints the pattern of the first loop that only a missing match could end and that the shell itself matches.
self_pattern() {
  local cmd kind cond pat
  cmd=$(cmdline "$1")
  [[ $cmd =~ ^[^\ ]*(bash|sh|dash)\ +-[a-z]*c\  ]] || return 1
  while read -r kind cond; do
    if [ "$kind" = while ]; then                # `while pgrep X && ...` has another way out
      [[ $cond =~ ^$PGREP$REDIRECTS$ ]] || continue
      pat=${BASH_REMATCH[2]}
    else                                        # `until ... || ...` has another way out
      [[ $cond != *'||'* && $cond =~ (^|'&&')[[:space:]]*'!'[[:space:]]*$PGREP$REDIRECTS($|'&&') ]] || continue
      pat=${BASH_REMATCH[3]}
    fi
    pat=${pat#[\"\']}; pat=${pat%[\"\']}
    if [[ -n $pat && $cmd =~ $pat ]]; then printf '%s' "$pat"; return 0; fi
  done < <(grep -oP '\b(while|until)\s+.*?(?=\s*;[;\s]*do\b)' <<<"$cmd")
  return 1
}

# Stuck now: self-matching, idling between polls, and nothing it could really be waiting for is running.
stuck_pattern() {
  local pat child other
  pat=$(self_pattern "$1") || return 1
  for child in $(pgrep -P "$1"); do
    case $(cat "/proc/$child/comm" 2>/dev/null) in sleep|pgrep|'') ;; *) return 1 ;; esac
  done
  for other in $(pgrep -f -- "$pat"); do
    case $(cat "/proc/$other/comm" 2>/dev/null) in pgrep|'') continue ;; esac    # another loop polling right now
    [ "$other" = "$$" ] || self_pattern "$other" >/dev/null || return 1
  done
  printf '%s' "$pat"
}

if [ $# -eq 0 ]; then
  for p in $(pgrep -x 'bash|sh|dash'); do
    pat=$(stuck_pattern "$p") && printf '%s\t%s\t%s\n' "$p" "$(ps -o etimes= -p "$p" | tr -d ' ')" "$pat"
  done
else
  for p in "$@"; do
    if pat=$(stuck_pattern "$p"); then kill -TERM "$p" && echo "stopped $p ($pat)"; else echo "kept $p: not stuck"; fi
  done
fi
exit 0
