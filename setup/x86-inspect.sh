#!/usr/bin/env bash
# After the first kexec start (2026-11-28 ~03:08 IST): the screen froze at "Reboot via kexec" and
# the laptop was switched off with the power button ~4 min later. This finds out whether the
# kexec'd PREEMPT kernel came up behind the frozen screen. It first disarms the boot-time check so
# nothing starts by itself, then saves the evidence to the stick and prints a short summary.
# Changes nothing else (no kernel, GRUB, firmware or harness change). Run it right after logging in:
#   sudo mount /dev/disk/by-label/UBUNTU-SERV /mnt
#   sudo bash /mnt/rtx86/x86-inspect.sh
set -u
STICK="$(cd "$(dirname "$0")" && pwd)"
[[ $EUID -eq 0 ]] || { echo "run with sudo"; exit 1; }
L=/var/lib/rtstudy-x86; C=$L/check
TS=$(date +%Y%m%dT%H%M%S)

echo "== 1. disarm: nothing starts by itself"
systemctl stop rtx86-check.service 2>/dev/null
for u in $(systemctl list-units --plain --no-legend 'rtx86-*' 'rtx86wd-*' | awk '{print $1}'); do
  echo "stopping $u"; systemctl stop "$u"
done
rm -f "$L/seq/ACTIVE"
[[ -e "$C/PENDING" ]] && mv "$C/PENDING" "$C/PENDING.disarmed-$TS" && echo "check disarmed"

D="$STICK/logs/inspect-$TS"; mkdir -p "$D"
echo "== 2. evidence to $D"
{ date -Is; uname -a; cat /proc/cmdline; kexec --version 2>&1; } > "$D/now.txt"
journalctl --list-boots --no-pager > "$D/boots.txt" 2>&1
for b in 0 -1 -2; do
  journalctl -b "$b" --no-pager -o short-iso-precise > "$D/journal-boot$b.txt" 2>&1
  journalctl -k -b "$b" --no-pager -o short-iso-precise > "$D/kernel-boot$b.txt" 2>&1
done
cp -r "$C" "$D/check" 2>/dev/null
cp -r "$L/seq" "$D/seq" 2>/dev/null
ls -la "$L" "$L/runs" > "$D/var-lib-ls.txt" 2>&1
for r in "$L"/runs/check-x86-20261128*/; do [[ -d "$r" ]] && cp -r "$r" "$D/"; done
cat /proc/fb > "$D/proc-fb.txt" 2>&1
grub-editenv /boot/grub/grubenv list > "$D/grubenv.txt" 2>&1
sync

echo "== 3. summary"
journalctl --list-boots --no-pager | tail -n 4 | awk '{print $1, $4, $5, $6, $8, $9, $10}'
for b in -1 0; do
  k=$(journalctl -k -b "$b" --no-pager 2>/dev/null | grep -m1 -o 'Linux version [^ ]*' | cut -d' ' -f3)
  echo "boot $b kernel: ${k:-none}"
done
echo "check attempts: $(cat "$C/attempts" 2>/dev/null || echo 0)   kexec verified: $([[ -e $C/boot_ok ]] && echo yes || echo no)"
echo "check log:"; sed 's/^/  /' "$C/check.log" 2>/dev/null || echo "  (none)"
sync
echo "== done. Photograph this screen, then type: sudo reboot  (it comes back in Windows)"
