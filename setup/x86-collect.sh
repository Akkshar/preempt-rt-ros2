#!/usr/bin/env bash
# Read-only evidence collection for a dry run or sequence that did not finish: copies the dry-run
# state, every run directory, the journals of the last boots, GRUB/EFI state and sensor names to
# the USB stick, and prints a short summary on screen. Changes nothing on the laptop.
#   sudo mount /dev/disk/by-label/UBUNTU-SERV /mnt && sudo bash /mnt/rtx86/x86-collect.sh
set -u
STICK="$(cd "$(dirname "$0")" && pwd)"
O="$STICK/logs/collect-$(date +%Y%m%dT%H%M%S)"
mkdir -p "$O"
[[ $EUID -eq 0 ]] || { echo "run with sudo"; exit 1; }
{ date -Is; uname -a; cat /proc/cmdline; timedatectl; } > "$O/now.txt" 2>&1
journalctl --list-boots --no-pager > "$O/boots.txt" 2>&1
for b in -1 -2 -3 -4 -5 -6 -7 -8 -9 -10; do
  journalctl -b "$b" --no-pager -o short-iso-precise > "$O/journal-boot$b.txt" 2>&1
  journalctl -b "$b" -k --no-pager -o short-iso-precise > "$O/kernel-boot$b.txt" 2>&1
done
journalctl --no-pager -u rtx86-dryrun.service -o short-iso-precise > "$O/dryrun-service-all-boots.txt" 2>&1
journalctl --no-pager -o short-iso-precise _SYSTEMD_UNIT=rtx86-dryrun.service + SYSLOG_IDENTIFIER=x86-dryrun.sh > "$O/dryrun-script.txt" 2>&1
journalctl --no-pager -o short-iso-precise --unit 'rtx86-*' --unit 'rtx86wd-*' > "$O/rtx86-units.txt" 2>&1
cp -r /var/lib/rtstudy-x86 "$O/var-lib-rtstudy-x86" 2>/dev/null
systemctl status rtx86-dryrun.service rtx86-seq.service --no-pager > "$O/units-status.txt" 2>&1
systemctl list-units --failed --no-pager > "$O/failed-units.txt" 2>&1
{ grub-editenv list; echo; efibootmgr -v; } > "$O/boot-state.txt" 2>&1
{ for z in /sys/class/thermal/thermal_zone*; do echo "$z $(cat "$z/type") $(cat "$z/temp")"; done
  for h in /sys/class/hwmon/hwmon*; do echo "$h $(cat "$h/name")"; done
  ls /sys/class/powercap/ ; ls /sys/class/power_supply/; } > "$O/sensors.txt" 2>&1
{ rfkill list; ip -br addr; lsmod; } > "$O/misc.txt" 2>&1
sync
echo "=== saved to $O"
echo "--- boots:"; tail -n 4 "$O/boots.txt"
echo "--- dry-run log:"; cat /var/lib/rtstudy-x86/dryrun/dryrun.log 2>/dev/null | tail -n 15 || echo "(none)"
echo "--- PENDING still set?"; ls -l /var/lib/rtstudy-x86/dryrun/ 2>&1
for r in /var/lib/rtstudy-x86/runs/*/; do
  [[ -d "$r" ]] || continue
  echo "--- run $r STATUS: $(cat "$r/STATUS" 2>/dev/null || echo 'none (did not finish)')"
  tail -n 8 "$r/run.log" 2>/dev/null
done
echo "--- dry-run service, previous boots:"; tail -n 12 "$O/dryrun-service-all-boots.txt"
sync
echo "=== done: you can power off (sudo poweroff) and go back to Windows"
