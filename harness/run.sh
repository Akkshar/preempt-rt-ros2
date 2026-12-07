#!/usr/bin/env bash
# One measurement run on the Pi. Runs as root inside its own transient systemd
# unit, started by the laptop's campaign.py, which then disconnects:
#   sudo systemd-run --unit=rtrun-<run_id> --collect \
#       /opt/rtstudy/harness/run.sh <cooled|throttled> <run_id> [ambient_C]
#
# Sequence: preflight record -> quiesce -> performance governor -> fan max and
# wait for START_TEMP_MAX_C -> fan to condition -> start watchdog unit ->
# phase 1 (stress-ng + cyclictest) -> phase 2 (stress-ng + ROS 2 loop) ->
# validity check -> manifest + checksums -> DONE marker.
#
# Every exit path re-enables thermal_zone0, stops the watchdog, unblocks Wi-Fi
# and restores the governor (EXIT trap). The run directory always ends with a
# STATUS file: VALID, INVALID <reason>, or ABORTED <reason>.
set -euo pipefail

HERE="$(cd "$(dirname "$0")" && pwd)"
# shellcheck source=params.env
. "$HERE/params.env"

COND="${1:?usage: run.sh <cooled|throttled> <run_id> [ambient_C]}"
RUN_ID="${2:?usage: run.sh <cooled|throttled> <run_id> [ambient_C]}"
AMBIENT_C="${3:-}"
case "$COND" in
  cooled)    FAN_STATE=$FAN_STATE_COOLED ;;
  throttled) FAN_STATE=$FAN_STATE_THROTTLED ;;
  *) echo "condition must be cooled|throttled" >&2; exit 1 ;;
esac
[[ "$RUN_ID" =~ ^[A-Za-z0-9._-]+$ ]] || { echo "bad run_id" >&2; exit 1; }

read -ra STRESS <<< "$STRESS_ARGS"   # params.env holds one string; split into argv once

RUNS_ROOT=/var/lib/rtstudy/runs
OUT="$RUNS_ROOT/$RUN_ID"
[[ -e "$OUT" ]] && { echo "run dir exists: $OUT (never overwrite raw data)" >&2; exit 1; }
mkdir -p "$OUT"
exec >"$OUT/run.log" 2>&1

ZONE=/sys/class/thermal/thermal_zone0
FAN=/sys/class/thermal/cooling_device0
WD_UNIT="rtwd-$RUN_ID"
BENCH_UNIT="rtrun-$RUN_ID"
WS=/opt/rtstudy/ws
# READY/go handshake (step 5; orchestration only, so not in the frozen params.env). The laptop
# writes GO_FILE as the login user; /tmp is shared with this unit (no PrivateTmp).
GO_FILE="/tmp/rtstudy-$RUN_ID.go"
GO_TIMEOUT_S=600
rm -f "$GO_FILE"
STATUS=""
declare -A OLD_GOV=()

log() { echo "$(date -Is) $*"; }
mono_ns() { python3 -c 'import time; print(time.clock_gettime_ns(time.CLOCK_MONOTONIC))'; }

cleanup() {
  local rc=$?
  set +e
  # Mark the benchmark finished BEFORE stopping the watchdog, so the
  # watchdog's own exit trap does not stop this unit mid-cleanup.
  : > "$OUT/.bench_done"
  timeout 20 systemctl stop "$WD_UNIT" 2>/dev/null
  echo enabled > "$ZONE/mode"
  pkill -x stress-ng 2>/dev/null
  # Wait for background children (stress-ng, sink) to exit: stress-ng writes its
  # final metrics AFTER the kill, which once landed after the checksums.
  wait 2>/dev/null
  for c in "${!OLD_GOV[@]}"; do echo "${OLD_GOV[$c]}" > "$c"; done
  rfkill unblock wifi 2>/dev/null
  rm -f "$GO_FILE"
  if [[ -z "$STATUS" ]]; then
    if grep -q ABORT_TEMP "$OUT/watchdog.csv" 2>/dev/null; then
      STATUS="ABORTED temperature reached ${ABORT_TEMP_C} C"
    else
      STATUS="ABORTED exit code $rc before completion"
    fi
  fi
  echo "$STATUS" > "$OUT/STATUS"
  # Last line of run.log BEFORE the checksums: nothing may write into $OUT after them.
  log "cleanup done: $STATUS"
  local sums
  sums=$(mktemp)
  (cd "$OUT" && find . -type f -print0 | sort -z | xargs -0 sha256sum > "$sums")
  chmod 644 "$sums"   # mktemp creates 0600; campaign.py pulls as the login user
  mv "$sums" "$OUT/SHA256SUMS"
  chmod -R a+rX "$OUT"
  exec >/dev/null 2>&1   # run.log is sealed; any stray output must not change it
}
trap cleanup EXIT
# systemctl stop (watchdog abort) sends SIGTERM; turn it into a normal exit
# so the EXIT trap always runs.
trap 'exit 143' TERM INT

# --- 1. Preflight record --------------------------------------------------------
log "run $RUN_ID condition=$COND"
{
  echo "run_id=$RUN_ID"
  echo "condition=$COND"
  echo "ambient_C=$AMBIENT_C"
  echo "kernel=$(uname -r)"
  echo "uname_v=$(uname -v)"
  echo "cmdline=$(cat /proc/cmdline)"
  echo "params_status=$PARAMS_STATUS"
  echo "params_sha256=$(sha256sum "$HERE/params.env" | cut -d' ' -f1)"
  echo "harness_sha256=$(cat "$HERE"/*.sh "$HERE/params.env" | sha256sum | cut -d' ' -f1)"
  echo "cyclictest=$(dpkg-query -W -f '${Version}' rt-tests 2>/dev/null)"
  echo "stress_ng=$(dpkg-query -W -f '${Version}' stress-ng 2>/dev/null)"
  echo "ros_rclcpp=$(dpkg-query -W -f '${Version}' ros-jazzy-rclcpp 2>/dev/null)"
  echo "logged_in_users=$(who | wc -l)"
  echo "start_wall=$(date -Is)"
} > "$OUT/manifest.env"
cp "$HERE/params.env" "$OUT/params.env"

# The firmware thermal limit is part of the throttled condition (config.txt temp_limit, lowered
# from the default 85 C so the fan-off condition throttles inside the 85 C safety abort; pilot
# 2026-10-21). A run under a different limit would not be the condition the manifest describes.
FW_TEMP_LIMIT=$(vcgencmd get_config temp_limit | cut -d= -f2)
echo "fw_temp_limit=$FW_TEMP_LIMIT" >> "$OUT/manifest.env"
if [[ -n "${TEMP_LIMIT_C:-}" && "$FW_TEMP_LIMIT" != "$TEMP_LIMIT_C" ]]; then
  STATUS="INVALID firmware temp_limit is $FW_TEMP_LIMIT, params expect $TEMP_LIMIT_C"
  exit 0
fi

# The thermal control path must be the one CLAUDE.md describes, or the
# condition would not be what the manifest says.
[[ "$(cat "$FAN/type")" == pwm-fan && "$(cat "$ZONE/type")" == cpu-thermal ]] \
  || { STATUS="INVALID unexpected thermal devices: $(cat "$FAN/type") / $(cat "$ZONE/type")"; exit 0; }

# --- 2. Quiesce -------------------------------------------------------------------
# Hard rule 1: nothing extra runs. Wi-Fi off (Ethernet stays for the pull-back).
rfkill block wifi || true
systemctl list-units --type=service --state=running --no-legend --plain \
  | awk '{print $1}' > "$OUT/services-running.txt"

# --- 3. CPU governor ------------------------------------------------------------
for c in /sys/devices/system/cpu/cpu[0-9]*/cpufreq/scaling_governor; do
  OLD_GOV[$c]=$(cat "$c")
  echo "$CPU_GOVERNOR" > "$c"
done

# --- 4. Thermal start state ------------------------------------------------------
echo disabled > "$ZONE/mode"
echo "$FAN_STATE_COOLED" > "$FAN/cur_state"
log "waiting for SoC <= ${START_TEMP_MAX_C} C"
waited=0
while (( $(cat "$ZONE/temp") > START_TEMP_MAX_C * 1000 )); do
  sleep 5; waited=$(( waited + 5 ))
  if (( waited >= START_TEMP_TIMEOUT_S )); then
    STATUS="INVALID start temperature not reached in ${START_TEMP_TIMEOUT_S}s"
    exit 0
  fi
done
echo "cooldown_wait_s=$waited" >> "$OUT/manifest.env"
echo "start_temp_mC=$(cat "$ZONE/temp")" >> "$OUT/manifest.env"

systemd-run --unit="$WD_UNIT" --collect --quiet \
  "$HERE/watchdog.sh" "$OUT/watchdog.csv" "$BENCH_UNIT"
sleep 1
systemctl is-active --quiet "$WD_UNIT" || { STATUS="INVALID watchdog failed to start"; exit 0; }

# --- 4b. Pre-heat (throttled condition, optional) ---------------------------------------
# With the fan stopped the SoC reached the firmware's soft temperature limit only after
# 1,071 s of a 1,200 s measurement (pilot-stress100-throttled-1, 2026-10-11). With
# PREHEAT_THROTTLED=1 the board is first heated under the study load, fan already in the
# throttled state, until the first thermal flag; the measured phases then start from the
# throttle point. This happens BEFORE the grace announcement, so campaign.py may still
# poll; the watchdog (85 C abort) is already running. The pre-heat stress-ng keeps
# running through the grace period and is replaced by phase 1's just before it starts.
PREHEAT_PID=""
if [[ "$COND" == throttled && "${PREHEAT_THROTTLED:-0}" == 1 ]]; then
  thr0=$(vcgencmd get_throttled | cut -d= -f2)
  echo "preheat_throttled_start=$thr0" >> "$OUT/manifest.env"
  # Only the sticky bits record the soft limit reliably (0.5 s polls never caught bit 3,
  # 2026-10-11), so they must be clear: reboot before a pre-heated run.
  if (( thr0 & 0xE0000 )); then
    STATUS="INVALID pre-heat needs clear sticky thermal flags, reboot first (throttled=$thr0)"
    exit 0
  fi
  echo "$FAN_STATE" > "$FAN/cur_state"
  log "pre-heat: stress-ng, fan state $FAN_STATE, until the first thermal flag (max ${PREHEAT_TIMEOUT_S:-1800}s)"
  # The timeout only bounds a stray stress-ng; it is stopped before phase 1. It covers the
  # longest wait for the laptop's go (step 5) as well.
  stress-ng "${STRESS[@]}" --timeout "$(( ${PREHEAT_TIMEOUT_S:-1800} + GRACE_S + GO_TIMEOUT_S + 120 ))s" \
    > "$OUT/stress-preheat.txt" 2>&1 &
  PREHEAT_PID=$!
  ph_start=$(date +%s%N); hit=""
  while (( ($(date +%s%N) - ph_start) / 1000000000 < ${PREHEAT_TIMEOUT_S:-1800} )); do
    t=$(vcgencmd get_throttled | cut -d= -f2)
    if (( t & (0x0E | 0xE0000) )); then hit=$t; break; fi
    sleep 1
  done
  { echo "preheat_start_wall_ns=$ph_start"
    echo "preheat_end_wall_ns=$(date +%s%N)"
    echo "preheat_s=$(( ($(date +%s%N) - ph_start) / 1000000000 ))"
    echo "preheat_flag=${hit:-none}"
    echo "preheat_end_temp_mC=$(cat "$ZONE/temp")"; } >> "$OUT/manifest.env"
  [[ -n "$hit" ]] || { STATUS="INVALID pre-heat reached no thermal flag in ${PREHEAT_TIMEOUT_S:-1800}s"; exit 0; }
  log "pre-heat: flag $hit reached"
fi

# --- 5. Grace period + READY/go handshake (hard rule 1) ------------------------------
# Phase 1 never starts before the laptop has confirmed that it will go silent. run.sh writes
# READY (ready_wall_ns, the earliest phase-1 start GRACE_S later, and the deadline for the go)
# into the manifest and waits. campaign.py, on its next successful poll, writes GO_FILE through
# one ssh command that also fixes the start: max(ready + GRACE_S, now + its own silence lead).
# From then on the laptop stays silent until the computed end. Before 2026-10-23 the start was
# announced without confirmation; three failed polls in a row (first minutes of a run) let a
# poll land 30 s into phase 1 (campaign-preempt-cooled-b run 8). When polls work, the start is
# ready + GRACE_S exactly as before, so the time between cool-down (or pre-heat) and phase 1
# is unchanged; only a late go lengthens it, and the manifest records by how much.
ready=$(date +%s%N)
deadline=$(( ready + GO_TIMEOUT_S * 1000000000 ))
{ echo "ready_wall_ns=$ready"
  echo "phase1_earliest_wall_ns=$(( ready + GRACE_S * 1000000000 ))"
  echo "go_deadline_wall_ns=$deadline"; } >> "$OUT/manifest.env"
log "READY: waiting for the laptop's go (max ${GO_TIMEOUT_S}s); phase 1 at least ${GRACE_S}s from now"
planned=""
while :; do
  if [[ -s "$GO_FILE" ]]; then planned=$(< "$GO_FILE"); break; fi
  (( $(date +%s%N) < deadline )) || break
  sleep 1
done
go_seen=$(date +%s%N)
[[ -n "$planned" ]] || { STATUS="INVALID no go from the laptop within ${GO_TIMEOUT_S}s of READY"; exit 0; }
if ! [[ "$planned" =~ ^[0-9]+$ ]] || (( planned < ready + GRACE_S * 1000000000 || planned <= go_seen )); then
  STATUS="INVALID bad go file: '$planned' (ready=$ready, seen=$go_seen)"
  exit 0
fi
{ echo "go_seen_wall_ns=$go_seen"
  echo "phase1_planned_wall_ns=$planned"
  echo "grace_actual_s=$(( (planned - ready) / 1000000000 ))"; } >> "$OUT/manifest.env"
log "go received; phase 1 in $(( (planned - go_seen) / 1000000000 ))s"
rem=$(( planned - $(date +%s%N) ))
if (( rem > 0 )); then
  sleep "$(( rem / 1000000000 )).$(printf '%09d' $(( rem % 1000000000 )))"
fi

echo "$FAN_STATE" > "$FAN/cur_state"
THR_BEFORE=$(vcgencmd get_throttled | cut -d= -f2)
{
  echo "fan_state=$(cat "$FAN/cur_state")"
  echo "throttled_before=$THR_BEFORE"
  # Bits 16-19 are sticky since boot. If any is already set, a new event of that kind
  # during this run is invisible in them (2026-10-14: after one throttled run every
  # later run started with 0x80000). Recorded so the analysis can tell.
  echo "sticky_preset=$(( (THR_BEFORE & 0xF0000) != 0 ))"
  echo "logged_in_users_at_start=$(who | wc -l)"
  # Monotonic/wall pair so watchdog (wall) and ROS 2 logs (monotonic) can be joined.
  echo "clock_pair=$(mono_ns) $(date +%s%N)"
} >> "$OUT/manifest.env"

# The load must cover every measured sample: stress-ng starts RAMP_S before the
# measurement and is stopped (SIGINT: it still prints its metrics) only after the
# measurement ends, so neither its start-up nor its teardown falls inside a phase.
# (Dry run 2026-10-11: with both started together, the loop's last ~2 s ran
# unloaded and a 520 us wake spike coincided with stress-ng's exit.)
stress_start() {  # $1 = output file
  stress-ng "${STRESS[@]}" --timeout "$(( PHASE_DURATION_S + 60 ))s" > "$1" 2>&1 &
  STRESS_PID=$!
  sleep "$RAMP_S"
}
stress_stop() {
  kill -INT "$STRESS_PID" 2>/dev/null || true
  wait "$STRESS_PID" || true
}

# --- 6. Phase 1: kernel layer -----------------------------------------------------
log "phase 1: stress-ng + cyclictest for ${PHASE_DURATION_S}s"
# Hand the load over from the pre-heat stress-ng: the unloaded gap is only its exit,
# and RAMP_S of load still precedes the measurement.
if [[ -n "$PREHEAT_PID" ]]; then
  kill -INT "$PREHEAT_PID" 2>/dev/null || true
  wait "$PREHEAT_PID" || true
fi
stress_start "$OUT/stress-phase1.txt"
echo "phase1_start_wall_ns=$(date +%s%N)" >> "$OUT/manifest.env"
cyclictest -m -S -p "$CYCLICTEST_PRIO" -i "$CYCLICTEST_INTERVAL_US" \
  -h "$CYCLICTEST_HIST_US" -q -D "${PHASE_DURATION_S}s" \
  --json="$OUT/cyclictest.json" > "$OUT/cyclictest-hist.txt"
echo "phase1_end_wall_ns=$(date +%s%N)" >> "$OUT/manifest.env"
stress_stop

# --- 7. Phase 2: application layer ----------------------------------------------
log "phase 2: stress-ng + ROS 2 control loop for ${PHASE_DURATION_S}s"
set +u
# shellcheck disable=SC1091
. /opt/ros/jazzy/setup.bash
# shellcheck disable=SC1091
. "$WS/install/setup.bash"
set -u
export ROS_AUTOMATIC_DISCOVERY_RANGE=LOCALHOST   # Jazzy replacement for ROS_LOCALHOST_ONLY
# systemd transient units have no HOME; rcl then aborts while locating its log
# directory (dry run 2026-10-11). Keep ROS's own logs with the run record.
export HOME=/root
export ROS_LOG_DIR="$OUT/ros-log"
BIN="$WS/install/ros2_loop/lib/ros2_loop"
QOS=(--qos-depth "$QOS_DEPTH" --reliability "$QOS_RELIABILITY" --dds-prio "$DDS_PRIO")
stress_start "$OUT/stress-phase2.txt"
echo "phase2_start_wall_ns=$(date +%s%N)" >> "$OUT/manifest.env"
# The loop spends 2 s on discovery before its first deadline; the sink must outlive
# the loop (dry run 2026-10-11: a sink running PHASE+2 s missed the last ~1 s).
"$BIN/sink_node" --out "$OUT/ros2-sink.csv" --duration "$(( PHASE_DURATION_S + 10 ))" "${QOS[@]}" \
  > "$OUT/ros2-sink.log" 2>&1 &
SINK_PID=$!
sleep 1
"$BIN/loop_node" --out "$OUT/ros2-loop.csv" --duration "$PHASE_DURATION_S" \
  --period-us "$LOOP_PERIOD_US" --prio "$LOOP_PRIO" --cpu "$LOOP_CPU" \
  --gpio-chip-label "$GPIO_CHIP_LABEL" --gpio-line "$GPIO_LINE" \
  --settle-s "$SETTLE_S" "${QOS[@]}" > "$OUT/ros2-loop.log" 2>&1
echo "phase2_end_wall_ns=$(date +%s%N)" >> "$OUT/manifest.env"
wait "$SINK_PID"
stress_stop

# --- 8. Validity ----------------------------------------------------------------
THR_AFTER=$(vcgencmd get_throttled | cut -d= -f2)
echo "throttled_after=$THR_AFTER" >> "$OUT/manifest.env"
echo "end_wall=$(date -Is)" >> "$OUT/manifest.env"
# Flags that belong to THIS run: the "currently" bits (0-3) at the end and in every
# watchdog sample since phase 1 started, plus sticky bits (16-19) newly set relative to
# throttled_before. Sticky bits left over from an earlier run in the same boot are not
# this run's events.
p1_ns=$(grep '^phase1_start_wall_ns=' "$OUT/manifest.env" | cut -d= -f2)
thr=$(( (THR_AFTER & 0xF) | (THR_AFTER & ~THR_BEFORE & 0xF0000) ))
while IFS=, read -r t_ns _ s_thr _; do
  [[ "$t_ns" =~ ^[0-9]+$ && "$s_thr" == 0x* ]] || continue
  (( t_ns >= p1_ns )) || continue
  thr=$(( thr | (s_thr & 0xF) | (s_thr & ~THR_BEFORE & 0xF0000) ))
done < "$OUT/watchdog.csv"
echo "throttled_run_flags=$(printf '0x%x' "$thr")" >> "$OUT/manifest.env"
UNDERVOLT_BITS=$(( (1<<0) | (1<<16) ))
THROTTLE_BITS=$(( (1<<1) | (1<<2) | (1<<3) | (1<<17) | (1<<18) | (1<<19) ))
if (( thr & UNDERVOLT_BITS )); then
  STATUS="INVALID under-voltage flag set (run flags=$(printf 0x%x "$thr"), throttled_after=$THR_AFTER)"
elif [[ "$COND" == cooled ]] && (( thr & THROTTLE_BITS )); then
  STATUS="INVALID throttle flag in cooled condition (run flags=$(printf 0x%x "$thr"), throttled_after=$THR_AFTER)"
else
  STATUS="VALID"
fi
log "status: $STATUS"
