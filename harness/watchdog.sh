#!/usr/bin/env bash
# Safety watchdog + telemetry logger for one measurement run. Runs on the Pi as
# root in its OWN systemd unit (separate session from the benchmark), started
# by run.sh via systemd-run. Identical in every run; stated in the method.
#
# Usage: watchdog.sh <out.csv> <benchmark-unit-name>
#
# Every WATCHDOG_PERIOD_S it logs SoC temperature, firmware throttle flags,
# ARM clock, fan state and RPM, and the UPS HAT gauge (read-only I2C).
# At ABORT_TEMP_C it stops the benchmark unit, pins the fan to max and
# re-enables the Linux thermal zone. The EXIT trap re-enables the zone on
# every path, including kill.
set -euo pipefail

HERE="$(cd "$(dirname "$0")" && pwd)"
# shellcheck source=params.env
. "$HERE/params.env"

OUT="${1:?usage: watchdog.sh <out.csv> <benchmark-unit>}"
BENCH_UNIT="${2:?usage: watchdog.sh <out.csv> <benchmark-unit>}"

ZONE=/sys/class/thermal/thermal_zone0
FAN=/sys/class/thermal/cooling_device0
# hwmon numbering shifts with attached hardware (the NVMe took hwmon1 on the
# v2 kernels, moving pwmfan from hwmon2 to hwmon3): find the fan by name.
RPM=""
for h in /sys/class/hwmon/hwmon*; do
  [[ "$(cat "$h/name" 2>/dev/null)" == pwmfan ]] && RPM="$h/fan1_input"
done
ABORT_MC=$(( ABORT_TEMP_C * 1000 ))

restore() {
  echo enabled > "$ZONE/mode" 2>/dev/null || true
}
# A benchmark must never run unwatched: whatever ends the watchdog (abort,
# error, kill) also stops the benchmark unit -- unless run.sh has already
# finished and written .bench_done before stopping us. --no-block: run.sh's
# cleanup stops this unit too, and two blocking stops would wait on each other.
DONE_MARK="$(dirname "$OUT")/.bench_done"
on_exit() {
  [[ -e "$DONE_MARK" ]] || systemctl stop --no-block "$BENCH_UNIT" 2>/dev/null || true
  restore
}
trap on_exit EXIT

# UPS HAT (E) at I2C 0x2d. Read-only: i2ctransfer writes only the register
# pointer. Never write to register 0x01 (0x55 there cuts power).
le16() { echo $(( $1 | ($2 << 8) )); }
hat_read() {  # reg nbytes -> space-separated decimal bytes, or empty on error
  i2ctransfer -y 1 w1@0x2d "$1" "r$2" 2>/dev/null \
    | awk '{for(i=1;i<=NF;i++) printf "%d ", strtonum($i)}'
}
hat_fields() {  # -> bat_mV,bat_mA,vbus_mV,vbus_mA,cell1..4_mV  (blank fields on error)
  local b c v bi
  read -ra b <<< "$(hat_read 0x20 4)"
  read -ra c <<< "$(hat_read 0x30 8)"
  # VBUS mV and mA (deviation D2, 2026-10-29: energy as charger-side input power; before D2 only mV).
  read -ra v <<< "$(hat_read 0x10 4)"
  if (( ${#b[@]} == 4 && ${#c[@]} == 8 && ${#v[@]} == 4 )); then
    bi=$(le16 "${b[2]}" "${b[3]}"); (( bi > 32767 )) && bi=$(( bi - 65536 ))
    echo "$(le16 "${b[0]}" "${b[1]}"),$bi,$(le16 "${v[0]}" "${v[1]}"),$(le16 "${v[2]}" "${v[3]}"),$(le16 "${c[0]}" "${c[1]}"),$(le16 "${c[2]}" "${c[3]}"),$(le16 "${c[4]}" "${c[5]}"),$(le16 "${c[6]}" "${c[7]}")"
  else
    echo ",,,,,,,"
  fi
}

echo "t_wall_ns,temp_mC,throttled,arm_hz,fan_state,fan_rpm,bat_mV,bat_mA,vbus_mV,vbus_mA,cell1_mV,cell2_mV,cell3_mV,cell4_mV,event" > "$OUT"

# PMIC rail readings (deviation D4, 2026-11-19: energy as the Pi 5 PMIC's rail power, after the HAT
# gauge was lost). One `vcgencmd pmic_read_adc` per sample, every ADC channel as the firmware prints
# it (NAME_A current / NAME_V volt), into pmic.csv beside watchdog.csv. Read-only. The header comes
# from the first reading; the firmware prints the channels in a fixed order.
PMIC_OUT="$(dirname "$OUT")/pmic.csv"
pmic_vals() {  # -> "names|values", comma-separated, in firmware order; empty on error
  vcgencmd pmic_read_adc 2>/dev/null | awk '
    { n = $1; v = $2; sub(/^.*=/, "", v); sub(/[AV]$/, "", v)
      names = names (names == "" ? "" : ",") n; vals = vals (vals == "" ? "" : ",") v }
    END { if (names != "") print names "|" vals }'
}
PMIC_HDR=""

while true; do
  t=$(date +%s%N)   # wall clock for joining logs; run.sh records the monotonic offset
  temp=$(cat "$ZONE/temp")
  thr=$(vcgencmd get_throttled | cut -d= -f2)
  arm=$(vcgencmd measure_clock arm | cut -d= -f2)
  fst=$(cat "$FAN/cur_state")
  rpm=$( [[ -n "$RPM" ]] && cat "$RPM" 2>/dev/null || echo "")
  event=""
  if (( temp >= ABORT_MC )); then
    event="ABORT_TEMP"
  fi
  echo "$t,$temp,$thr,$arm,$fst,$rpm,$(hat_fields),$event" >> "$OUT"
  pv=$(pmic_vals || true)   # a failed read must never end the watchdog (set -e)
  if [[ -n "$pv" ]]; then
    if [[ -z "$PMIC_HDR" ]]; then
      PMIC_HDR="${pv%%|*}"
      echo "t_wall_ns,$PMIC_HDR" > "$PMIC_OUT"
    fi
    [[ "${pv%%|*}" == "$PMIC_HDR" ]] && echo "$t,${pv#*|}" >> "$PMIC_OUT"
  fi
  if [[ -n "$event" ]]; then
    systemctl stop --no-block "$BENCH_UNIT" 2>/dev/null || true
    echo "$FAN_STATE_COOLED" > "$FAN/cur_state" 2>/dev/null || true
    restore
    echo "$(date +%s%N),,,,,,,,,,,,,,ABORT_ACTIONS_DONE" >> "$OUT"
    exit 2
  fi
  sleep "$WATCHDOG_PERIOD_S"
done
