#!/usr/bin/env bash
# Foreground x86 dry run with live progress, for when the boot-time dry run (x86-dryrun.sh) did not
# finish. Run AFTER x86-collect.sh, logged in, on the kernel to test (normally the RT kernel):
#   sudo bash /mnt/rtx86/x86-dryrun-now.sh
# Uses the same dry-run harness copy (/opt/rtstudy/harness-x86-dryrun: 60 s phases, start gate 80 C,
# abort 99 C) but a 10 min cool-down limit, prints the package temperature and the run log every
# 15 s, stops the run after 30 min at the latest, and copies everything to the USB stick.
# A functional test, not study data (a user is logged in).
set -u
STICK="$(cd "$(dirname "$0")" && pwd)"
[[ $EUID -eq 0 ]] || { echo "run with sudo"; exit 1; }
H=/opt/rtstudy/harness-x86-dryrun-now
rm -rf "$H"; cp -r /opt/rtstudy/harness-x86-dryrun "$H"
sed -i 's/^START_TEMP_TIMEOUT_S=.*/START_TEMP_TIMEOUT_S=600/' "$H/params-x86.env"
grep -E '^(PHASE_DURATION_S|START_TEMP_MAX_C|START_TEMP_TIMEOUT_S|ABORT_TEMP_C)=' "$H/params-x86.env"
# shellcheck disable=SC2034  # SYS is read by the sourced x86-paths.sh
SYS=/sys
# shellcheck source=../harness/x86/x86-paths.sh
. /opt/rtstudy/harness-x86/x86-paths.sh
tc() { local v; v=$(pkg_temp_mC); if [[ -n "$v" ]]; then echo $(( v / 1000 )); else echo "?"; fi; }
echo "kernel $(uname -r); package sensor: ${PKG_TEMP:-NONE}; now $(tc) C; AC: $(ac_online)"
ID="dryrun-now-x86-$(date +%Y%m%dT%H%M%S)"; R=/var/lib/rtstudy-x86/runs/$ID; U="rtx86-$ID"
systemd-run --unit="$U" --collect "$H/run-x86.sh" "$ID" "$(uname -r)" || { echo "systemd-run failed"; exit 1; }
trap 'echo "stopping $U"; systemctl stop "$U"; sleep 3' INT TERM
t0=$SECONDS
while systemctl is-active --quiet "$U"; do
  sleep 15
  printf '%4ds  pkg %s C  | %s\n' $(( SECONDS - t0 )) "$(tc)" "$(tail -n 1 "$R/run.log" 2>/dev/null)"
  if (( SECONDS - t0 > 1800 )); then echo "30 min limit: stopping the run"; systemctl stop "$U"; sleep 5; break; fi
done
echo "=== STATUS: $(cat "$R/STATUS" 2>/dev/null || echo 'none')"
tail -n 25 "$R/run.log" 2>/dev/null
O="$STICK/logs/$ID"; mkdir -p "$O"
cp -r "$R" "$O/" 2>/dev/null
journalctl -b --no-pager -o short-iso-precise > "$O/journal-this-boot.txt" 2>&1
journalctl --no-pager -u "$U" -u "rtx86wd-$ID" > "$O/units.txt" 2>&1
rfkill unblock all 2>/dev/null || true
sync
echo "=== copied to $O -- you can power off (sudo poweroff) and go back to Windows"
