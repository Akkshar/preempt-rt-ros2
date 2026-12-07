#!/usr/bin/env bash
# Safety watchdog + telemetry for one x86 run (laptop). Runs as root in its OWN systemd unit,
# started by run-x86.sh. The x86 counterpart of harness/watchdog.sh.
#
# Usage: watchdog-x86.sh <out.csv> <benchmark-unit-name>
#
# Every WATCHDOG_PERIOD_S it logs the CPU package temperature, the mean and minimum current CPU
# frequency, the RAPL energy counters (package, and psys = whole platform when present), the summed
# thermal-throttle counters, and whether mains power is connected. At ABORT_TEMP_C it stops the
# benchmark unit. The laptop's own thermal management is never disabled, so there is nothing to
# restore. X86_SYS (default /sys) exists only so the WSL tests can point at a fake tree.
set -euo pipefail

HERE="$(cd "$(dirname "$0")" && pwd)"
# shellcheck source=params-x86.env
. "$HERE/params-x86.env"
OUT="${1:?usage: watchdog-x86.sh <out.csv> <benchmark-unit>}"
BENCH_UNIT="${2:?usage: watchdog-x86.sh <out.csv> <benchmark-unit>}"
SYS="${X86_SYS:-/sys}"

# shellcheck source=x86-paths.sh
. "$HERE/x86-paths.sh"
ABORT_MC=$(( ABORT_TEMP_C * 1000 ))
DONE_MARK="$(dirname "$OUT")/.bench_done"
on_exit() {
  # A benchmark must never run unwatched (as on the Pi), unless run-x86.sh already finished.
  [[ -e "$DONE_MARK" ]] || systemctl stop --no-block "$BENCH_UNIT" 2>/dev/null || true
}
trap on_exit EXIT

echo "t_wall_ns,pkg_temp_mC,freq_mean_khz,freq_min_khz,rapl_pkg_uj,rapl_psys_uj,core_throttle_total,pkg_throttle,ac_online,event" > "$OUT"
while true; do
  t=$(date +%s%N)
  temp=$(pkg_temp_mC)
  read -r fmean fmin <<< "$(freq_stats)"
  event=""
  if [[ -n "$temp" ]] && (( temp >= ABORT_MC )); then event="ABORT_TEMP"; fi
  echo "$t,$temp,$fmean,$fmin,$(rd "$RAPL_PKG"),$(rd "$RAPL_PSYS"),$(throttle_total),$(rd "$PKG_THR"),$(ac_online),$event" >> "$OUT"
  if [[ -n "$event" ]]; then
    systemctl stop --no-block "$BENCH_UNIT" 2>/dev/null || true
    echo "$(date +%s%N),,,,,,,,,ABORT_ACTIONS_DONE" >> "$OUT"
    exit 2
  fi
  sleep "$WATCHDOG_PERIOD_S"
done
