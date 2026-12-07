#!/usr/bin/env bash
# Fan calibration: RPM at each pwm-fan cooling state, Pi idle. Runs on the Pi as root:
#   sudo /opt/rtstudy/harness/fan-rpm.sh
# Writes /var/lib/rtstudy/calib/fan-rpm-<UTC timestamp>.csv (pulled into data/raw/fan-calibration/).
# Linux thermal zone disabled for the duration (trap re-enables it on every exit);
# firmware throttling stays active. Aborts above SAFE_MAX_C, well below the 85 C rule.
set -euo pipefail

SETTLE_S=20
SAMPLES=10
SAFE_MAX_C=70
ZONE=/sys/class/thermal/thermal_zone0
FAN=/sys/class/thermal/cooling_device0
RPM=""
for h in /sys/class/hwmon/hwmon*; do
  [[ "$(cat "$h/name" 2>/dev/null)" == pwmfan ]] && RPM="$h/fan1_input"
done
[[ -n "$RPM" ]] || { echo "pwmfan hwmon not found" >&2; exit 1; }
[[ "$(cat "$FAN/type")" == pwm-fan ]] || { echo "cooling_device0 is not pwm-fan" >&2; exit 1; }

OUTDIR=/var/lib/rtstudy/calib
mkdir -p "$OUTDIR"
OUT="$OUTDIR/fan-rpm-$(date -u +%Y%m%dT%H%M%SZ).csv"

trap 'echo enabled > "$ZONE/mode"' EXIT
echo disabled > "$ZONE/mode"

{
  echo "# fan calibration, kernel $(uname -r), $(date -Is), idle, zone disabled, settle ${SETTLE_S}s"
  echo "# pwm path: $(readlink -f "$FAN/device" 2>/dev/null)  rpm path: $RPM  max_state: $(cat "$FAN/max_state")"
  echo "state,sample,rpm,temp_mC"
} > "$OUT"

for state in 4 3 2 1 0; do
  echo "$state" > "$FAN/cur_state"
  sleep "$SETTLE_S"
  for s in $(seq 1 "$SAMPLES"); do
    t=$(cat "$ZONE/temp")
    if (( t > SAFE_MAX_C * 1000 )); then
      echo "# ABORT: ${t} mC > ${SAFE_MAX_C} C" >> "$OUT"
      echo "$(( ${FAN_MAX:-4} ))" > "$FAN/cur_state"
      exit 2
    fi
    echo "$state,$s,$(cat "$RPM"),$t" >> "$OUT"
    sleep 1
  done
done
echo 4 > "$FAN/cur_state"   # leave the fan at max until the zone takes over again
echo "$OUT"
