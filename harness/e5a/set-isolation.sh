#!/usr/bin/env bash
# E5a (paper/e5a-isolation-rule.md): add or remove the CPU-isolation tokens on the kernel command
# line. Runs on the Pi as root; approved per use (CLAUDE.md hard rule 5). Deployed as
# /opt/rtstudy/set-isolation.sh, outside every harness folder, so no harness_sha256 changes.
#   sudo /opt/rtstudy/set-isolation.sh on|off
#
# cmdline.txt must be a single line. Every existing isolcpus= or irqaffinity= token is removed
# first; "on" then appends exactly "isolcpus=domain,managed_irq,3 irqaffinity=0-2". A timestamped
# backup is kept next to the file. Takes effect at the next boot; this script does not reboot.
# Check after the reboot with `cat /proc/cmdline`.
set -euo pipefail

MODE="${1:?usage: set-isolation.sh on|off}"
case "$MODE" in on|off) ;; *) echo "usage: set-isolation.sh on|off" >&2; exit 1 ;; esac
CMD="${RTSTUDY_CMDLINE_TXT:-/boot/firmware/cmdline.txt}"   # override for the laptop test only
TOKENS="isolcpus=domain,managed_irq,3 irqaffinity=0-2"

n=$(grep -c '' "$CMD" || true)
[[ "$n" == 1 ]] || { echo "expected exactly one line in $CMD, found $n" >&2; exit 1; }
line=$(head -n 1 "$CMD")
kept=$(printf '%s\n' "$line" | tr ' ' '\n' | grep -v -E '^(isolcpus|irqaffinity)=' | grep -v '^$' | paste -sd ' ' -)
[[ -n "$kept" ]] || { echo "refusing: $CMD would be empty" >&2; exit 1; }
if [[ "$MODE" == on ]]; then new="$kept $TOKENS"; else new="$kept"; fi

cp -p "$CMD" "$CMD.bak-isolation-$(date +%Y%m%dT%H%M%S)"
printf '%s\n' "$new" > "$CMD"
cat "$CMD"
sync
echo "isolation $MODE written to $CMD; it takes effect at the next boot"
