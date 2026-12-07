#!/usr/bin/env bash
# One-time x86 dry run, started at boot by rtx86-dryrun.service (armed by setup/x86-bootstrap.sh).
# Runs the harness copy /opt/rtstudy/harness-x86-dryrun (60 s phases, start gate 80 C, abort 99 C)
# once on the running kernel, copies the run directory and checks to the USB stick, disarms
# itself, and reboots into Windows: directly when the firmware starts Windows first (now), or via
# a GRUB one-shot to its Windows entry when GRUB would start next (ubuntu first in BootOrder).
# Not study data: a functional test before the parameters are frozen.
set -uo pipefail
STATE=/var/lib/rtstudy-x86/dryrun
[[ -e "$STATE/PENDING" ]] || exit 0
rm -f "$STATE/PENDING"                                 # one attempt only, whatever happens
LOG="$STATE/dryrun.log"
log() { echo "$(date -Is) $*" | tee -a "$LOG"; }
log "dry run on $(uname -r); settling 180 s"
{
  echo "cmdline: $(cat /proc/cmdline)"
  echo "thp: $(cat /sys/kernel/mm/transparent_hugepage/enabled 2>/dev/null || echo absent)"
  echo "i915 loaded: $(grep -c '^i915 ' /proc/modules)"
  echo "vm.compact_unevictable_allowed: $(cat /proc/sys/vm/compact_unevictable_allowed 2>/dev/null)"
  echo "rcupdate.rcu_normal: $(cat /sys/module/rcupdate/parameters/rcu_normal 2>/dev/null)"
  echo "drm drivers: $(for c in /sys/class/drm/card*/device/driver; do basename "$(readlink -f "$c")"; done 2>/dev/null | sort -u | tr '\n' ' ')"
  efibootmgr 2>/dev/null | grep -E '^Boot(Order|Current|Next)'
} >> "$LOG" 2>&1
sleep 180
ID="dryrun-x86-$(date +%Y%m%dT%H%M%S)"
systemd-run --unit="rtx86-$ID" --wait --collect \
  /opt/rtstudy/harness-x86-dryrun/run-x86.sh "$ID" "$(uname -r)"
log "run-x86.sh exit $?; STATUS: $(cat "/var/lib/rtstudy-x86/runs/$ID/STATUS" 2>/dev/null)"
# Back to Windows. If the firmware starts Windows next anyway (BootNext, else the first active
# BootOrder entry is not ubuntu), set nothing: a GRUB one-shot that GRUB never reads would stay in
# grubenv and send the user's next "ESC -> ubuntu" boot to Windows. Only if GRUB starts next does
# a one-shot to GRUB's Windows entry make sense.
grub_next() {
  local out nxt first; out=$(efibootmgr 2>/dev/null) || return 1
  nxt=$(sed -n 's/^BootNext: \([0-9A-Fa-f]\{4\}\).*/\1/p' <<<"$out")
  first=${nxt:-$(sed -n 's/^BootOrder: \([0-9A-Fa-f]\{4\}\).*/\1/p' <<<"$out")}
  [[ -n "$first" ]] && grep -qE "^Boot${first}\* ubuntu" <<<"$out"
}
WIN=$(grep -o "osprober-efi-[0-9A-Za-z-]*" /boot/grub/grub.cfg | head -1)
if ! grub_next; then
  log "the firmware starts Windows next (BootOrder/BootNext): no GRUB one-shot needed"
elif [[ -n "$WIN" ]] && grub-reboot "$WIN"; then
  log "GRUB starts next: one-shot to its Windows entry ($WIN)"
else
  log "GRUB starts next but has no Windows entry: Ubuntu boots next"
fi
M=/mnt/rtx86-stick
mkdir -p "$M"
if mount /dev/disk/by-label/UBUNTU-SERV "$M" 2>>"$LOG"; then
  mkdir -p "$M/rtx86/logs"
  cp -r "/var/lib/rtstudy-x86/runs/$ID" "$M/rtx86/logs/" 2>>"$LOG"
  journalctl -b --no-pager > "$M/rtx86/logs/journal-dryrun-boot.txt" 2>/dev/null
  cp "$LOG" "$M/rtx86/logs/"
  sync; umount "$M"
else
  log "stick not found: results stay in /var/lib/rtstudy-x86/runs/$ID"
fi
sync
systemctl reboot
