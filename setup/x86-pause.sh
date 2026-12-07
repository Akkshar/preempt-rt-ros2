#!/usr/bin/env bash
# Pause the x86 rounds and collect the evidence, e.g. after the laptop was found somewhere it should
# not be. Stops the sequencer and any run in progress (that run is not counted and is repeated
# later), removes ACTIVE so nothing starts at the next boot, KEEPS the position (next/retries) so
# x86-start-seq.sh (without --fresh) can continue later, then runs x86-collect.sh and prints the
# sequencer log and the status of every run. Run it soon after logging in:
#   sudo mount /dev/disk/by-label/UBUNTU-SERV /mnt && sudo bash /mnt/rtx86/x86-pause.sh
set -u
STICK="$(cd "$(dirname "$0")" && pwd)"
[[ $EUID -eq 0 ]] || { echo "run with sudo"; exit 1; }
S=/var/lib/rtstudy-x86/seq
echo "== pausing"
rm -f "$S/ACTIVE"
systemctl stop rtx86-seq.service 2>/dev/null
for u in $(systemctl list-units --plain --no-legend 'rtx86-*' 'rtx86wd-*' | awk '{print $1}'); do
  [[ "$u" == rtx86-seq.service || "$u" == rtx86-dryrun.service || "$u" == rtx86-check.service ]] && continue
  echo "stopping $u"; systemctl stop "$u"
done
echo "position kept: next=$(cat "$S/next" 2>/dev/null || echo 0) retries=$(cat "$S/retries" 2>/dev/null || echo 0)"
echo "== collecting"
bash "$STICK/x86-collect.sh" > /dev/null 2>&1
cp -r "$S" "$(ls -d "$STICK"/logs/collect-* | tail -1)/seq-state" 2>/dev/null
sync
echo "== boot order: $(efibootmgr | sed -n 's/^BootOrder: //p')  current: $(efibootmgr | sed -n 's/^BootCurrent: //p')"
echo "== sequencer log (last 25 lines)"; tail -n 25 "$S/seq.log" 2>/dev/null
echo "== runs"
for r in /var/lib/rtstudy-x86/runs/x86-*/; do
  [[ -d "$r" ]] && printf '%-60s %s\n' "$(basename "$r")" "$(cat "$r/STATUS" 2>/dev/null || echo 'no STATUS')"
done
echo "== boots (last 12)"; journalctl --list-boots --no-pager | tail -n 12 | awk '{print $1, $4, $5, $6, $8, $9, $10}'
sync
echo "== done: photograph this screen, then: sudo poweroff, and go back to Windows"
