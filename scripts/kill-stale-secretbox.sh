#!/bin/bash
# A stopped process can be an intentional breakpoint. Never stop every match.
set -euo pipefail

usage() {
  echo "Usage: ./scripts/kill-stale-secretbox.sh [min_age_seconds | --kill PID]"
  echo "List stopped SecretBox processes owned by this user. Age means process lifetime."
  echo "Prefer Stop in Xcode. --kill forcibly ends one stopped instance and loses unsaved work."
}

min_age=0
selected=
case "${1:-}" in
  -h|--help) usage; exit 0 ;;
  --kill)
    [[ $# == 2 && "$2" =~ ^[1-9][0-9]*$ ]] || { usage >&2; exit 2; }
    selected=$2
    ;;
  "")
    [[ $# == 0 ]] || { usage >&2; exit 2; }
    ;;
  *)
    [[ $# == 1 && "$1" =~ ^[0-9]+$ ]] || { usage >&2; exit 2; }
    min_age=$1
    ;;
esac

# Read executable paths only. Matching argv could select an editor or a shell
# containing the path. On macOS, X alone means traced, not stopped.
matches=$(ps -ww -axo pid=,uid=,stat=,etime=,comm= | awk -v uid="$EUID" -v min="$min_age" -v pid="$selected" '
  $2 == uid && $3 ~ /^T/ && /\/SecretBox\.app\/Contents\/MacOS\/SecretBox$/ {
    if (pid != "" && "p" $1 != "p" pid) next
    clock = $4
    days = 0
    if (clock ~ /-/) { split(clock, parts, "-"); days = parts[1]; clock = parts[2] }
    n = split(clock, h, ":")
    age = days * 86400 + (n == 3 ? h[1] * 3600 : 0) + h[n-1] * 60 + h[n]
    if (age >= min) print $1, age
  }')

if [[ -n "$selected" ]]; then
  [[ -n "$matches" ]] || { echo "No matching stopped SecretBox process for this user." >&2; exit 1; }
  kill -KILL "$selected"
elif [[ -n "$matches" ]]; then
  printf 'PID  AGE_SECONDS\n%s\n' "$matches"
else
  echo "No matching stopped SecretBox processes."
fi
