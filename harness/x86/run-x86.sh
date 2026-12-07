#!/usr/bin/env bash
# One x86 measurement run on the laptop (paper/x86-replication-plan.md). Runs as root in its own
# transient systemd unit, started by seq-x86.sh:
#   systemd-run --unit=rtx86-<run_id> --wait --collect /opt/rtstudy/harness-x86/run-x86.sh <run_id> <kernel>
#
# Same sequence as harness/run.sh where the platform allows: preflight record -> quiesce ->
# performance governor -> wait for the start temperature -> watchdog unit -> quiet grace ->
# phase 1 (stress-ng + cyclictest) -> phase 2 (stress-ng + ROS 2 loop) -> validity -> manifest +
# checksums. Not here: fan pinning and the thermal-zone switch (the laptop's EC controls its fans,
# and its thermal management stays on), the Pi firmware checks, the GPIO toggle (no GPIO), and the
# READY/go handshake (nothing contacts the laptop during a run).
#
# Every exit path stops the watchdog, unblocks radios and restores the governor (EXIT trap). The
# run directory always ends with STATUS: VALID, INVALID <reason>, or ABORTED <reason>.
set -euo pipefail

HERE="$(cd "$(dirname "$0")" && pwd)"
# shellcheck source=params-x86.env
. "$HERE/params-x86.env"
RUN_ID="${1:?usage: run-x86.sh <run_id> <expected uname -r>}"
EXPECT_KERNEL="${2:?usage: run-x86.sh <run_id> <expected uname -r>}"
[[ "$RUN_ID" =~ ^[A-Za-z0-9._-]+$ ]] || { echo "bad run_id" >&2; exit 1; }
SYS="${X86_SYS:-/sys}"
RUNS_ROOT="${X86_RUNS_ROOT:-/var/lib/rtstudy-x86/runs}"
WS="${X86_WS:-/opt/rtstudy/ws}"

read -ra STRESS <<< "$STRESS_ARGS"
OUT="$RUNS_ROOT/$RUN_ID"
[[ -e "$OUT" ]] && { echo "run dir exists: $OUT (never overwrite raw data)" >&2; exit 1; }
mkdir -p "$OUT"
exec >"$OUT/run.log" 2>&1

# shellcheck source=x86-paths.sh
. "$HERE/x86-paths.sh"
WD_UNIT="rtx86wd-$RUN_ID"
BENCH_UNIT="rtx86-$RUN_ID"
STATUS=""
declare -A OLD_GOV=()

log() { echo "$(date -Is) $*"; }
# /proc/sys/kernel/tainted; bit 7 (128) = D, the kernel has oopsed since boot (deviation X2).
tainted() { cat "${X86_TAINT_FILE:-/proc/sys/kernel/tainted}" 2>/dev/null || echo 0; }
oopsed() { (( $(tainted) & 128 )); }
mono_ns() { python3 -c 'import time; print(time.clock_gettime_ns(time.CLOCK_MONOTONIC))'; }

cleanup() {
  local rc=$?
  set +e
  : > "$OUT/.bench_done"
  timeout 20 systemctl stop "$WD_UNIT" 2>/dev/null
  pkill -x stress-ng 2>/dev/null
  wait 2>/dev/null
  for c in "${!OLD_GOV[@]}"; do echo "${OLD_GOV[$c]}" > "$c"; done
  rfkill unblock all 2>/dev/null
  if [[ -z "$STATUS" ]]; then
    if grep -q ABORT_TEMP "$OUT/watchdog.csv" 2>/dev/null; then
      STATUS="ABORTED temperature reached ${ABORT_TEMP_C} C"
    else
      STATUS="ABORTED exit code $rc before completion"
    fi
  fi
  echo "$STATUS" > "$OUT/STATUS"
  log "cleanup done: $STATUS"
  local sums
  sums=$(mktemp)
  (cd "$OUT" && find . -type f -print0 | sort -z | xargs -0 sha256sum > "$sums")
  chmod 644 "$sums"
  mv "$sums" "$OUT/SHA256SUMS"
  chmod -R a+rX "$OUT"
  exec >/dev/null 2>&1
}
trap cleanup EXIT
trap 'exit 143' TERM INT

# --- 1. Preflight record --------------------------------------------------------
log "run $RUN_ID platform=$PLATFORM expected_kernel=$EXPECT_KERNEL"
dmi() { cat "$SYS/class/dmi/id/$1" 2>/dev/null || echo ""; }
{
  echo "run_id=$RUN_ID"
  echo "platform=$PLATFORM"
  echo "condition=as-shipped"
  echo "kernel=$(uname -r)"
  echo "expected_kernel=$EXPECT_KERNEL"
  echo "uname_v=$(uname -v)"
  echo "cmdline=$(cat /proc/cmdline)"
  echo "cpu_model=$(grep -m1 '^model name' /proc/cpuinfo | cut -d: -f2- | sed 's/^ *//')"
  echo "microcode=$(grep -m1 '^microcode' /proc/cpuinfo | cut -d: -f2- | sed 's/^ *//')"
  echo "online_cpus=$(nproc)"
  echo "dmi_product=$(dmi product_name)"
  echo "bios_version=$(dmi bios_version)"
  echo "no_turbo=$(cat "$SYS/devices/system/cpu/intel_pstate/no_turbo" 2>/dev/null)"
  echo "pstate_status=$(cat "$SYS/devices/system/cpu/intel_pstate/status" 2>/dev/null)"
  echo "charge_end_threshold=$(cat "$SYS"/class/power_supply/BAT*/charge_control_end_threshold 2>/dev/null | head -1)"
  echo "battery_capacity_pct=$(cat "$SYS"/class/power_supply/BAT*/capacity 2>/dev/null | head -1)"
  echo "pkg_temp_path=$PKG_TEMP"
  echo "rapl_pkg_path=$RAPL_PKG"
  echo "rapl_psys_path=$RAPL_PSYS"
  echo "rapl_pkg_max_uj=$(cat "$(dirname "${RAPL_PKG:-/nonexistent}")/max_energy_range_uj" 2>/dev/null)"
  echo "rapl_psys_max_uj=$(cat "$(dirname "${RAPL_PSYS:-/nonexistent}")/max_energy_range_uj" 2>/dev/null)"
  echo "params_status=$PARAMS_STATUS"
  echo "params_sha256=$(sha256sum "$HERE/params-x86.env" | cut -d' ' -f1)"
  echo "harness_sha256=$(cat "$HERE"/*.sh "$HERE/params-x86.env" | sha256sum | cut -d' ' -f1)"
  echo "cyclictest=$(dpkg-query -W -f '${Version}' rt-tests 2>/dev/null)"
  echo "stress_ng=$(dpkg-query -W -f '${Version}' stress-ng 2>/dev/null)"
  echo "ros_rclcpp=$(dpkg-query -W -f '${Version}' ros-jazzy-rclcpp 2>/dev/null)"
  echo "logged_in_users=$(who | wc -l)"
  echo "ac_online_start=$(ac_online)"
  echo "thp_enabled=$(cat "$SYS/kernel/mm/transparent_hugepage/enabled" 2>/dev/null || echo absent)"
  echo "i915_loaded=$(grep -c '^i915 ' "${X86_MODULES_FILE:-/proc/modules}" 2>/dev/null)"
  echo "nouveau_loaded=$(grep -c '^nouveau ' "${X86_MODULES_FILE:-/proc/modules}" 2>/dev/null)"
  echo "kernel_tainted_start=$(tainted)"
  # RT-only defaults kept as part of the RT model, as on the Pi (recorded, not equalized):
  echo "compact_unevictable_allowed=$(cat /proc/sys/vm/compact_unevictable_allowed 2>/dev/null)"
  echo "rcu_normal=$(cat "$SYS/module/rcupdate/parameters/rcu_normal" 2>/dev/null)"
  echo "start_wall=$(date -Is)"
} > "$OUT/manifest.env"
cp "$HERE/params-x86.env" "$OUT/params-x86.env"

[[ "$(uname -r)" == "$EXPECT_KERNEL" ]] \
  || { STATUS="INVALID running kernel $(uname -r), expected $EXPECT_KERNEL"; exit 0; }
CMDLINE=" $(cat "${X86_CMDLINE_FILE:-/proc/cmdline}") "
for tok in $REQUIRED_CMDLINE; do
  [[ "$CMDLINE" == *" $tok "* ]] || { STATUS="INVALID kernel command line lacks $tok"; exit 0; }
done
[[ "$(grep -c '^nouveau ' "${X86_MODULES_FILE:-/proc/modules}" 2>/dev/null)" == 0 ]] \
  || { STATUS="INVALID nouveau is loaded"; exit 0; }
oopsed && { STATUS="INVALID the kernel has oopsed since boot (tainted=$(tainted))"; exit 0; }
[[ -n "$PKG_TEMP" ]] || { STATUS="INVALID no package temperature sensor found"; exit 0; }
if [[ "$REQUIRE_AC" == 1 && "$(ac_online)" != 1 ]]; then
  STATUS="INVALID not on mains power at start (ac_online=$(ac_online))"; exit 0
fi

# --- 2. Quiesce -------------------------------------------------------------------
# Nothing extra runs (hard rule 1): radios off; nothing contacts the laptop during a run.
rfkill block all || true
systemctl list-units --type=service --state=running --no-legend --plain \
  | awk '{print $1}' > "$OUT/services-running.txt"

# --- 3. CPU governor and turbo ------------------------------------------------------
for c in "$SYS"/devices/system/cpu/cpu[0-9]*/cpufreq/scaling_governor; do
  OLD_GOV[$c]=$(cat "$c")
  echo "$CPU_GOVERNOR" > "$c"
done
NT="$SYS/devices/system/cpu/intel_pstate/no_turbo"
if [[ -n "${NO_TURBO:-}" ]]; then
  OLD_GOV[$NT]=$(cat "$NT" 2>/dev/null)          # restored by cleanup like the governors
  echo "$NO_TURBO" > "$NT" 2>/dev/null
  [[ "$(cat "$NT" 2>/dev/null)" == "$NO_TURBO" ]] \
    || { STATUS="INVALID could not set intel_pstate/no_turbo=$NO_TURBO"; exit 0; }
  echo "no_turbo_during_run=$(cat "$NT")" >> "$OUT/manifest.env"
fi

# --- 4. Start temperature ----------------------------------------------------------
log "waiting for package temperature <= ${START_TEMP_MAX_C} C (now $(pkg_temp_mC) mC)"
waited=0
while (( $(pkg_temp_mC) > START_TEMP_MAX_C * 1000 )); do
  sleep 5; waited=$(( waited + 5 ))
  (( waited % 60 )) || log "cooldown ${waited}s pkg_temp_mC=$(pkg_temp_mC)"
  if (( waited >= START_TEMP_TIMEOUT_S )); then
    STATUS="INVALID start temperature not reached in ${START_TEMP_TIMEOUT_S}s"; exit 0
  fi
done
echo "cooldown_wait_s=$waited" >> "$OUT/manifest.env"
echo "start_temp_mC=$(pkg_temp_mC)" >> "$OUT/manifest.env"

systemd-run --unit="$WD_UNIT" --collect --quiet \
  ${X86_SYS:+--setenv=X86_SYS="$X86_SYS"} "$HERE/watchdog-x86.sh" "$OUT/watchdog.csv" "$BENCH_UNIT"
sleep 1
systemctl is-active --quiet "$WD_UNIT" || { STATUS="INVALID watchdog failed to start"; exit 0; }

# --- 5. Quiet grace ------------------------------------------------------------------
log "grace ${GRACE_S}s before phase 1"
sleep "$GRACE_S"
{
  echo "throttle_total_before=$(throttle_total)"
  echo "pkg_throttle_before=$(rd "$PKG_THR")"
  echo "logged_in_users_at_start=$(who | wc -l)"
  echo "clock_pair=$(mono_ns) $(date +%s%N)"
} >> "$OUT/manifest.env"

stress_start() {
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
export ROS_AUTOMATIC_DISCOVERY_RANGE=LOCALHOST
export HOME=/root
export ROS_LOG_DIR="$OUT/ros-log"
BIN="$WS/install/ros2_loop/lib/ros2_loop"
QOS=(--qos-depth "$QOS_DEPTH" --reliability "$QOS_RELIABILITY" --dds-prio "$DDS_PRIO")
stress_start "$OUT/stress-phase2.txt"
echo "phase2_start_wall_ns=$(date +%s%N)" >> "$OUT/manifest.env"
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
{
  echo "throttle_total_after=$(throttle_total)"
  echo "pkg_throttle_after=$(rd "$PKG_THR")"
  echo "ac_online_end=$(ac_online)"
  echo "kernel_tainted_end=$(tainted)"
  echo "end_wall=$(date -Is)"
} >> "$OUT/manifest.env"
# One condition (as-shipped cooling): thermal throttling is recorded, not a reason to discard.
if [[ "$REQUIRE_AC" == 1 && "$(ac_online)" != 1 ]]; then
  STATUS="INVALID mains power lost during the run"
elif oopsed; then
  STATUS="INVALID the kernel oopsed during the run (tainted=$(tainted))"
elif [[ "$(who | wc -l)" != "$(grep '^logged_in_users=' "$OUT/manifest.env" | cut -d= -f2)" ]]; then
  STATUS="INVALID a login session started or ended during the run"
else
  STATUS="VALID"
fi
log "status: $STATUS"
