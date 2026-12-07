#!/bin/bash
# shellcheck disable=SC2153  # LOOP_PRIO, DDS_PRIO etc. come from params.env (sourced at run time)
# iomix check (paper/iomix-check-rule.md). NOT a study run. Runs a sequence of 600 s phase-2-like
# runs on the booted kernel, cooled setup as run.sh: A = stress + ROS 2 (DDS FIFO DDS_PRIO),
# B = stress + ROS 2 (DDS normal priority), C = stress alone.
# E3 (paper/e3-transport-rule.md): S = as A with FASTDDS_BUILTIN_TRANSPORTS=SHM (shared memory
# only), U = as A with FASTDDS_BUILTIN_TRANSPORTS=UDPv4 (UDP only). A, B and C leave the variable
# unset (Fast DDS defaults), exactly as before.
# E3-D1: X / Y = as A with the XML default profile e3-shm-only.xml / e3-udp-only.xml (next to this
# script) via FASTRTPS_DEFAULT_PROFILES_FILE; D / V / W = discovery range SUBNET with default /
# SHM / UDPv4 builtin transports. Every other variant keeps ROS_AUTOMATIC_DISCOVERY_RANGE=LOCALHOST.
# Run as root in its own systemd unit, e.g.:
#   sudo systemd-run --unit=iomixchk --collect /tmp/iomix-check.sh /var/lib/rtstudy/iomix-check/<id> "A B C B C A C A B"
# Every exit path re-enables thermal_zone0, restores the governor, unblocks Wi-Fi and stops
# what it started (by PID). Aborts at ABORT_TEMP_C (85 C).
set -euo pipefail
OUT_ROOT=${1:?out root}
SEQ=${2:?sequence, e.g. "A B C B C A C A B"}
HARNESS=/opt/rtstudy/harness
. "$HARNESS/params.env"
read -ra STRESS <<< "$STRESS_ARGS"
PHASE_S=${PHASE_S:-$PHASE_DURATION_S}
WS=/opt/rtstudy/ws
ZONE=/sys/class/thermal/thermal_zone0
FAN=/sys/class/thermal/cooling_device0
ABORT_TEMP_C=${ABORT_TEMP_C:-85}
[[ -e "$OUT_ROOT" ]] && { echo "exists: $OUT_ROOT (never overwrite)" >&2; exit 1; }
mkdir -p "$OUT_ROOT"
exec >"$OUT_ROOT/check.log" 2>&1
log() { echo "$(date -Is) $*"; }

declare -A OLD_GOV=()
STRESS_PID="" SINK_PID="" LOOP_PID="" MON_PID=""
cleanup() {
  set +e
  for p in $LOOP_PID $SINK_PID; do kill -INT "$p" 2>/dev/null; done
  [[ -n "$STRESS_PID" ]] && kill -INT "$STRESS_PID" 2>/dev/null
  [[ -n "$MON_PID" ]] && kill "$MON_PID" 2>/dev/null
  wait 2>/dev/null
  echo enabled > "$ZONE/mode"
  for c in "${!OLD_GOV[@]}"; do echo "${OLD_GOV[$c]}" > "$c"; done
  rfkill unblock wifi 2>/dev/null
  log "cleanup done; thermal zone $(cat "$ZONE/mode")"
  date -Is > "$OUT_ROOT/END"
  chmod -R a+rX "$OUT_ROOT"
}
trap cleanup EXIT
trap 'exit 143' TERM INT

{
  echo "kernel=$(uname -r)"; echo "seq=$SEQ"; echo "phase_s=$PHASE_S"
  echo "params_sha256=$(sha256sum "$HARNESS/params.env" | cut -d' ' -f1)"
  echo "script_sha256=$(sha256sum "$0" | cut -d' ' -f1)"
  echo "stress_args=$STRESS_ARGS"; echo "loop_prio=$LOOP_PRIO"; echo "dds_prio_A=$DDS_PRIO"
  echo "fan_state_cooled=$FAN_STATE_COOLED"; echo "start_temp_max_c=$START_TEMP_MAX_C"
  echo "ros_automatic_discovery_range=LOCALHOST (per run in run.env from E3-D1)"
  echo "start=$(date -Is)"
} > "$OUT_ROOT/info.env"

[[ "$(cat "$FAN/type")" == pwm-fan && "$(cat "$ZONE/type")" == cpu-thermal ]] || { log "unexpected thermal devices"; exit 1; }
rfkill block wifi || true
for c in /sys/devices/system/cpu/cpu[0-9]*/cpufreq/scaling_governor; do
  OLD_GOV[$c]=$(cat "$c"); echo "$CPU_GOVERNOR" > "$c"
done
echo disabled > "$ZONE/mode"
echo "$FAN_STATE_COOLED" > "$FAN/cur_state"

monitor() {  # $1 = csv; temp/flags/clock every 0.5 s; aborts the whole check at ABORT_TEMP_C
  echo "t_wall_ns,temp_mC,throttled,arm_khz,fan_state" > "$1"
  while :; do
    t=$(cat "$ZONE/temp")
    echo "$(date +%s%N),$t,$(vcgencmd get_throttled | cut -d= -f2),$(cat /sys/devices/system/cpu/cpu0/cpufreq/scaling_cur_freq),$(cat "$FAN/cur_state")" >> "$1"
    if (( t >= ABORT_TEMP_C * 1000 )); then
      echo "ABORT ${ABORT_TEMP_C} C at $(date -Is) temp_mC=$t" > "$OUT_ROOT/ABORTED"
      kill -TERM $$ ; exit 0
    fi
    sleep 0.5
  done
}
snap() {  # $1 = dir, $2 = before|after
  cat /proc/softirqs > "$1/softirqs-$2.txt"
  cat /proc/interrupts > "$1/interrupts-$2.txt"
  cat /proc/stat > "$1/stat-$2.txt"
  ps -eLo tid,cls,rtprio,psr,time,comm --no-headers > "$1/threads-$2.txt"
  vcgencmd get_throttled | cut -d= -f2 > "$1/throttled-$2.txt"
}

set +u
. /opt/ros/jazzy/setup.bash
. "$WS/install/setup.bash"
set -u
export ROS_AUTOMATIC_DISCOVERY_RANGE=LOCALHOST
export HOME=/root
BIN="$WS/install/ros2_loop/lib/ros2_loop"
XML_DIR=$(dirname "$(readlink -f "$0")")
for f in e3-shm-only.xml e3-udp-only.xml; do
  [[ -r "$XML_DIR/$f" ]] && echo "xml_${f%.xml}_sha256=$(sha256sum "$XML_DIR/$f" | cut -d' ' -f1)" >> "$OUT_ROOT/info.env"
done

i=0
for v in $SEQ; do
  i=$((i + 1))
  d="$OUT_ROOT/$(printf %02d $i)-$v"; mkdir -p "$d"
  tp="" prof="" range=LOCALHOST
  case "$v" in
    A) dds=$DDS_PRIO ;; B) dds=0 ;; C) dds="" ;;
    S) dds=$DDS_PRIO; tp=SHM ;; U) dds=$DDS_PRIO; tp=UDPv4 ;;
    X) dds=$DDS_PRIO; prof="$XML_DIR/e3-shm-only.xml" ;;
    Y) dds=$DDS_PRIO; prof="$XML_DIR/e3-udp-only.xml" ;;
    D) dds=$DDS_PRIO; range=SUBNET ;;
    V) dds=$DDS_PRIO; range=SUBNET; tp=SHM ;;
    W) dds=$DDS_PRIO; range=SUBNET; tp=UDPv4 ;;
    *) log "bad variant $v"; exit 1 ;;
  esac
  [[ -z "$prof" || -r "$prof" ]] || { log "run $i: missing profile $prof"; exit 1; }
  if [[ -n "$tp" ]]; then export FASTDDS_BUILTIN_TRANSPORTS=$tp; else unset FASTDDS_BUILTIN_TRANSPORTS; fi
  if [[ -n "$prof" ]]; then export FASTRTPS_DEFAULT_PROFILES_FILE=$prof; else unset FASTRTPS_DEFAULT_PROFILES_FILE; fi
  export ROS_AUTOMATIC_DISCOVERY_RANGE=$range
  waited=0
  while (( $(cat "$ZONE/temp") > START_TEMP_MAX_C * 1000 )); do
    sleep 5; waited=$((waited + 5))
    (( waited >= START_TEMP_TIMEOUT_S )) && { log "run $i: start temperature not reached"; exit 1; }
  done
  log "run $i variant $v (dds_prio=${dds:-none}, transports=${tp:-default}, profile=${prof:+$(basename "$prof")}, range=$range) start temp $(cat "$ZONE/temp") after ${waited}s"
  { echo "variant=$v"; echo "dds_prio=${dds:-none}"; echo "fastdds_builtin_transports=${tp:-default}"
    echo "fastrtps_profile=${prof:+$(basename "$prof")}"; echo "discovery_range=$range"
    echo "cooldown_wait_s=$waited"; echo "start_temp_mC=$(cat "$ZONE/temp")"; } > "$d/run.env"
  monitor "$d/monitor.csv" & MON_PID=$!
  stress-ng "${STRESS[@]}" --timeout "$((PHASE_S + 60))s" > "$d/stress.txt" 2>&1 & STRESS_PID=$!
  sleep "$RAMP_S"
  snap "$d" before
  echo "start_wall_ns=$(date +%s%N)" >> "$d/run.env"
  if [[ -n "$dds" ]]; then
    export ROS_LOG_DIR="$d/ros-log"
    QOS=(--qos-depth "$QOS_DEPTH" --reliability "$QOS_RELIABILITY" --dds-prio "$dds")
    "$BIN/sink_node" --out "$d/ros2-sink.csv" --duration "$((PHASE_S + 10))" "${QOS[@]}" > "$d/ros2-sink.log" 2>&1 & SINK_PID=$!
    sleep 1
    "$BIN/loop_node" --out "$d/ros2-loop.csv" --duration "$PHASE_S" --period-us "$LOOP_PERIOD_US" \
      --prio "$LOOP_PRIO" --cpu "$LOOP_CPU" --gpio-chip-label "$GPIO_CHIP_LABEL" --gpio-line "$GPIO_LINE" \
      --settle-s "$SETTLE_S" "${QOS[@]}" > "$d/ros2-loop.log" 2>&1 & LOOP_PID=$!
    wait "$LOOP_PID"; LOOP_PID=""
    echo "end_wall_ns=$(date +%s%N)" >> "$d/run.env"
    snap "$d" after
    wait "$SINK_PID"; SINK_PID=""
  else
    sleep "$((PHASE_S + 1))"   # same span as the loop (discovery ~1 s + PHASE_S)
    echo "end_wall_ns=$(date +%s%N)" >> "$d/run.env"
    snap "$d" after
  fi
  kill -INT "$STRESS_PID" 2>/dev/null || true; wait "$STRESS_PID" || true; STRESS_PID=""
  kill "$MON_PID" 2>/dev/null || true; wait "$MON_PID" 2>/dev/null || true; MON_PID=""
  log "run $i variant $v done: $(grep -E 'metrc.*iomix' "$d/stress.txt" | tr -s ' ')"
done
log "sequence complete"
