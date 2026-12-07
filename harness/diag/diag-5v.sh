#!/bin/bash
# 5 V supply diagnostic (2026-11-17, after energy-2 under-voltage). NOT a study run; nothing is counted.
# Logs the Pi's 5 V input (PMIC EXT5V_V), get_throttled, SoC temperature and ARM clock as fast as
# vcgencmd allows, through: idle IDLE_S -> study stress-ng load LOAD_S -> idle IDLE_S.
# Safety: aborts the load at 85 C. The thermal zone and fan are left as they are (never disabled).
# Processes are stopped by PID. Needs passwordless sudo for vcgencmd (user OK in chat).
#   usage: diag-5v.sh <out-dir> [IDLE_S] [LOAD_S]
set -u
OUT=${1:?out dir}; IDLE_S=${2:-120}; LOAD_S=${3:-900}
mkdir -p "$OUT"
CSV="$OUT/diag-5v.csv"
STRESS_PID=""
cleanup() {
  [ -n "$STRESS_PID" ] && kill "$STRESS_PID" 2>/dev/null && wait "$STRESS_PID" 2>/dev/null
  date -u +%FT%TZ > "$OUT/END"
}
trap cleanup EXIT INT TERM

{
  echo "start_utc=$(date -u +%FT%TZ)"; echo "kernel=$(uname -r)"; echo "boot_id=$(cat /proc/sys/kernel/random/boot_id)"
  echo "uptime_s=$(cut -d' ' -f1 /proc/uptime)"; echo "idle_s=$IDLE_S"; echo "load_s=$LOAD_S"
  echo "throttled_start=$(sudo -n vcgencmd get_throttled | cut -d= -f2)"
  echo "thermal_mode=$(cat /sys/class/thermal/thermal_zone0/mode)"
  echo "fan_state=$(cat /sys/class/thermal/cooling_device0/cur_state 2>/dev/null)"
  echo "stress_args=--cpu 4 --cpu-load 100 --cpu-method matrixprod --vm 1 --vm-bytes 256M --iomix 1 --temp-path /var/tmp"
} > "$OUT/info.env"

echo "t_wall_ns,up_s,phase,ext5v_V,throttled,temp_mC,arm_khz,fan_state" > "$CSV"
# Phases are timed with the monotonic uptime clock: a wall-clock jump (time sync after boot,
# 2026-11-18) must not shorten them.
up() { cut -d. -f1 /proc/uptime; }
t0=$(up)
phase=idle1
aborted=0
while :; do
  el=$(( $(up) - t0 ))
  if [ "$phase" = idle1 ] && [ $el -ge "$IDLE_S" ]; then
    phase=load
    stress-ng --cpu 4 --cpu-load 100 --cpu-method matrixprod --vm 1 --vm-bytes 256M --iomix 1 \
      --temp-path /var/tmp --timeout "$((LOAD_S + 30))s" > "$OUT/stress.txt" 2>&1 &
    STRESS_PID=$!
  elif [ "$phase" = load ] && [ $el -ge $((IDLE_S + LOAD_S)) ]; then
    kill "$STRESS_PID" 2>/dev/null; wait "$STRESS_PID" 2>/dev/null; STRESS_PID=""
    phase=idle2
  elif [ "$phase" = idle2 ] && [ $el -ge $((2 * IDLE_S + LOAD_S)) ]; then
    break
  fi
  v=$(sudo -n vcgencmd pmic_read_adc EXT5V_V | sed -n 's/.*=\([0-9.]*\)V.*/\1/p')
  th=$(sudo -n vcgencmd get_throttled | cut -d= -f2)
  tc=$(cat /sys/class/thermal/thermal_zone0/temp)
  ak=$(cat /sys/devices/system/cpu/cpu0/cpufreq/scaling_cur_freq)
  fs=$(cat /sys/class/thermal/cooling_device0/cur_state 2>/dev/null)
  echo "$(date +%s%N),$(cut -d" " -f1 /proc/uptime),$phase,$v,$th,$tc,$ak,$fs" >> "$CSV"
  if [ "$tc" -ge 85000 ]; then
    echo "ABORT 85 C at $(date -u +%FT%TZ) temp_mC=$tc" > "$OUT/ABORTED"; aborted=1
    break
  fi
done
echo "throttled_end=$(sudo -n vcgencmd get_throttled | cut -d= -f2)" >> "$OUT/info.env"
echo "aborted=$aborted" >> "$OUT/info.env"
journalctl -k -b --no-pager > "$OUT/kernel-log.txt" 2>&1   # whole boot (wall-clock --since is unsafe after a clock jump)
