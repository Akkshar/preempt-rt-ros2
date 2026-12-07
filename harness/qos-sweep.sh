#!/usr/bin/env bash
# Pilot tool: ROS 2 message loss / pub->sub latency under the study's stress-ng load,
# across QoS and middleware-priority settings. Runs on the Pi as root:
#   sudo /opt/rtstudy/harness/qos-sweep.sh [seconds_per_run]
# Output: /var/lib/rtstudy/pilot/qos-<UTC>/<config>-r<rep>/{ros2-loop.csv,ros2-sink.csv,*.log}
# Fan pinned at max, performance governor, thermal zone disabled; all restored on exit.
set -euo pipefail

HERE="$(cd "$(dirname "$0")" && pwd)"
# shellcheck source=params.env
. "$HERE/params.env"
read -ra STRESS <<< "$STRESS_ARGS"
DUR="${1:-30}"
REPS=2
#        name            depth  reliability   dds-prio
CONFIGS=("rel10          10     reliable      0"
         "rel1000        1000   reliable      0"
         "be1000         1000   best_effort   0"
         "rel10-fifo70   10     reliable      70"
         "rel1000-fifo70 1000   reliable      70")
# Override with SWEEP="name depth rel prio;name depth rel prio;..."
if [[ -n "${SWEEP:-}" ]]; then IFS=';' read -ra CONFIGS <<< "$SWEEP"; fi

ZONE=/sys/class/thermal/thermal_zone0
FAN=/sys/class/thermal/cooling_device0
ROOT=/var/lib/rtstudy/pilot/qos-$(date -u +%Y%m%dT%H%M%SZ)
mkdir -p "$ROOT"
declare -A OLD_GOV=()
cleanup() {
  set +e
  pkill -x stress-ng; wait
  echo enabled > "$ZONE/mode"
  for c in "${!OLD_GOV[@]}"; do echo "${OLD_GOV[$c]}" > "$c"; done
  chmod -R a+rX "$ROOT"
}
trap cleanup EXIT
for c in /sys/devices/system/cpu/cpu[0-9]*/cpufreq/scaling_governor; do
  OLD_GOV[$c]=$(cat "$c"); echo "$CPU_GOVERNOR" > "$c"
done
echo disabled > "$ZONE/mode"
echo "$FAN_STATE_COOLED" > "$FAN/cur_state"

set +u
# shellcheck disable=SC1091
. /opt/ros/jazzy/setup.bash
# shellcheck disable=SC1091
. /opt/rtstudy/ws/install/setup.bash
set -u
export ROS_AUTOMATIC_DISCOVERY_RANGE=LOCALHOST HOME=/root
BIN=/opt/rtstudy/ws/install/ros2_loop/lib/ros2_loop

{ echo "kernel=$(uname -r)"; echo "dur_s=$DUR"; echo "reps=$REPS"; echo "stress=$STRESS_ARGS"
  printf 'config=%s\n' "${CONFIGS[@]}"; } > "$ROOT/sweep.env"

for rep in $(seq 1 "$REPS"); do
  # Interleave: forward order on odd reps, reverse on even, so drift is not tied to a config.
  order=("${CONFIGS[@]}")
  (( rep % 2 == 0 )) && mapfile -t order < <(printf '%s\n' "${CONFIGS[@]}" | tac)
  for cfg in "${order[@]}"; do
    read -r name depth rel dprio <<< "$cfg"
    d="$ROOT/$name-r$rep"; mkdir -p "$d"
    export ROS_LOG_DIR="$d/ros-log"
    echo "$(date -Is) $name rep $rep temp $(( $(cat "$ZONE/temp") / 1000 ))C"
    stress-ng "${STRESS[@]}" --timeout "$(( DUR + 8 ))s" > "$d/stress.txt" 2>&1 &
    sp=$!
    sleep 2
    q=(--qos-depth "$depth" --reliability "$rel" --dds-prio "$dprio")
    "$BIN/sink_node" --out "$d/ros2-sink.csv" --duration "$(( DUR + 5 ))" "${q[@]}" > "$d/sink.log" 2>&1 &
    kp=$!
    sleep 1
    "$BIN/loop_node" --out "$d/ros2-loop.csv" --duration "$DUR" --settle-s 1 \
      --gpio-line "$GPIO_LINE" --gpio-chip-label "$GPIO_CHIP_LABEL" "${q[@]}" > "$d/loop.log" 2>&1
    wait "$kp" || echo "sink exit $?" >> "$d/sink.log"
    wait "$sp" || true
    sleep 5
  done
done
echo "DONE $ROOT"
