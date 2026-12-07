#!/usr/bin/env bash
# WSL test of the x86 harness (run as root: wsl -u root bash harness/x86/tests/test-x86.sh).
# Real stress-ng, cyclictest and the ROS 2 loop (built in WSL); fake sysfs (no RAPL, coretemp or
# cpufreq in WSL) and stand-ins for systemd-run / systemctl / rfkill (WSL runs without systemd).
# Short phases (15 s). Timings are meaningless here; this checks the flow and the files.
set -uo pipefail
REPO="$(cd "$(dirname "$0")/../../.." && pwd)"
WS="${X86_TEST_WS:-/home/user/rt-study/ros_ws}"
T=$(mktemp -d)
fail=0
check() { if eval "$2"; then echo "  ok   $1"; else echo "  FAIL $1   ($2)"; fail=1; fi; }

# --- fake sysfs -----------------------------------------------------------------------------
S=$T/sys
mk() { mkdir -p "$(dirname "$S/$1")"; echo "$2" > "$S/$1"; }
mk class/thermal/thermal_zone0/type x86_pkg_temp
mk class/thermal/thermal_zone0/temp 45000
mk class/powercap/intel-rapl:0/name package-0
mk class/powercap/intel-rapl:0/energy_uj 1000000
mk class/powercap/intel-rapl:0/max_energy_range_uj 262143328850
mk class/powercap/intel-rapl:1/name psys
mk class/powercap/intel-rapl:1/energy_uj 5000000
mk class/powercap/intel-rapl:1/max_energy_range_uj 262143328850
for c in 0 1 2 3; do
  mk devices/system/cpu/cpu$c/cpufreq/scaling_cur_freq $(( 2400000 + c * 100000 ))
  mk devices/system/cpu/cpu$c/cpufreq/scaling_governor powersave
  mk devices/system/cpu/cpu$c/thermal_throttle/core_throttle_count 3
done
mk devices/system/cpu/cpu0/thermal_throttle/package_throttle_count 7
mk devices/system/cpu/intel_pstate/no_turbo 0
mk devices/system/cpu/intel_pstate/status active
mk class/power_supply/AC0/type Mains
mk class/power_supply/AC0/online 1
mk class/power_supply/BAT0/type Battery
mk class/power_supply/BAT0/capacity 80
mk class/power_supply/BAT0/charge_control_end_threshold 80
mk class/dmi/id/product_name "ROG Zephyrus M16 GU603ZW_GU603ZW"
mk class/dmi/id/bios_version GU603ZW.TEST
mk kernel/mm/transparent_hugepage/enabled "always madvise [never]"
# kernel parity (REQUIRED_CMDLINE): a fake /proc/cmdline with the tokens, a /proc/modules without
# i915 or nouveau, and an untainted kernel (deviation X2)
echo "BOOT_IMAGE=/boot/vmlinuz-test root=UUID=x ro module_blacklist=i915,nouveau transparent_hugepage=never" > "$T/cmdline"
echo "snd_hda_intel 61440 3 - Live 0x0000000000000000" > "$T/modules"
echo 0 > "$T/tainted"

# --- stand-ins for systemd-run / systemctl / rfkill ----------------------------------------------
SH=$T/shim; mkdir -p "$SH" "$T/units"
cat > "$SH/systemd-run" <<EOF
#!/bin/bash
unit=""; wait=0; args=()
while [[ \$# -gt 0 ]]; do case "\$1" in
  --unit=*) unit="\${1#--unit=}";; --setenv=*) export "\${1#--setenv=}";; --wait) wait=1;;
  --collect|--quiet) ;; *) args+=("\$1");; esac; shift; done
if (( wait )); then "\${args[@]}"; exit \$?; fi
setsid "\${args[@]}" >/dev/null 2>&1 & echo \$! > "$T/units/\$unit.pid"
EOF
cat > "$SH/systemctl" <<EOF
#!/bin/bash
echo "systemctl \$*" >> "$T/units/systemctl.log"
u="\${@: -1}"; f="$T/units/\$u.pid"
case "\$1" in
  is-active) [[ -f "\$f" ]] && kill -0 "\$(cat "\$f")" 2>/dev/null ;;
  stop) [[ -f "\$f" ]] && kill "\$(cat "\$f")" 2>/dev/null; exit 0 ;;
  list-units) echo "ssh.service loaded active running OpenBSD Secure Shell server" ;;
  *) exit 0 ;;
esac
EOF
printf '#!/bin/bash\necho "rfkill $*" >> %s/units/rfkill.log\n' "$T" > "$SH/rfkill"
chmod +x "$SH"/*

# --- harness copy with test parameters ---------------------------------------------------------
H=$T/harness; mkdir -p "$H"
cp "$REPO"/harness/x86/*.sh "$H/"
sed -e 's/^PHASE_DURATION_S=.*/PHASE_DURATION_S=15/' -e 's/^GRACE_S=.*/GRACE_S=2/' \
    -e 's/^SETTLE_AFTER_BOOT_S=.*/SETTLE_AFTER_BOOT_S=0/' -e 's/^PARAMS_STATUS=.*/PARAMS_STATUS="TEST"/' \
    "$REPO/harness/x86/params-x86.env" > "$H/params-x86.env"
export X86_SYS=$S X86_RUNS_ROOT=$T/runs X86_WS=$WS PATH="$SH:$PATH" X86_CMDLINE_FILE=$T/cmdline X86_MODULES_FILE=$T/modules X86_TAINT_FILE=$T/tainted
K=$(uname -r)

echo "1. full run (15 s phases)"
bash "$H/run-x86.sh" t1 "$K"
R=$T/runs/t1
check "STATUS VALID" "[ \"\$(cat $R/STATUS)\" = VALID ]"
for f in manifest.env params-x86.env watchdog.csv cyclictest-hist.txt cyclictest.json ros2-loop.csv ros2-sink.csv stress-phase1.txt stress-phase2.txt run.log SHA256SUMS services-running.txt; do
  check "file $f" "[ -s $R/$f ]"
done
check "checksums verify" "(cd $R && sha256sum -c --quiet SHA256SUMS)"
check "manifest: platform, cpu, rapl path, AC" "grep -q '^platform=x86' $R/manifest.env && grep -q '^cpu_model=.' $R/manifest.env && grep -q '^rapl_pkg_path=.*intel-rapl:0' $R/manifest.env && grep -q '^ac_online_start=1' $R/manifest.env"
check "manifest: phase timestamps" "grep -q '^phase2_end_wall_ns=' $R/manifest.env"
check "manifest: THP never, i915 not loaded" "grep -q '^thp_enabled=always madvise \[never\]' $R/manifest.env && grep -q '^i915_loaded=0' $R/manifest.env"
check "manifest: nouveau not loaded, taint 0 at start and end (X2)" "grep -q '^nouveau_loaded=0' $R/manifest.env && grep -q '^kernel_tainted_start=0' $R/manifest.env && grep -q '^kernel_tainted_end=0' $R/manifest.env"
check "watchdog rows with temp, freq, rapl, throttle" "awk -F, 'NR>1 && \$2==45000 && \$3==2550000 && \$4==2400000 && \$5==1000000 && \$7==12 && \$9==1' $R/watchdog.csv | grep -q ."
check "watchdog sampled through the run (>= 40 rows)" "[ \$(wc -l < $R/watchdog.csv) -ge 40 ]"
check "ROS 2 loop ~15,000 cycles" "[ \$(wc -l < $R/ros2-loop.csv) -ge 14000 ]"
check "stress used one cpu worker per CPU" "grep -q 'dispatching hogs: $(nproc) cpu' $R/stress-phase1.txt"
check "governor restored" "[ \"\$(cat $S/devices/system/cpu/cpu0/cpufreq/scaling_governor)\" = powersave ]"
check "turbo off during the run, restored after" "grep -q '^no_turbo_during_run=1' $R/manifest.env && [ \"\$(cat $S/devices/system/cpu/intel_pstate/no_turbo)\" = 0 ]"
check "radios blocked then unblocked" "grep -q 'rfkill block all' $T/units/rfkill.log && grep -q 'rfkill unblock all' $T/units/rfkill.log"

echo "2. wrong kernel -> INVALID, nothing measured"
bash "$H/run-x86.sh" t2 "6.12.105-rt-v2"
check "INVALID running kernel" "grep -q '^INVALID running kernel' $T/runs/t2/STATUS"
check "no cyclictest output" "[ ! -e $T/runs/t2/cyclictest-hist.txt ]"

echo "3. not on mains -> INVALID"
echo 0 > "$S/class/power_supply/AC0/online"
bash "$H/run-x86.sh" t3 "$K"
check "INVALID not on mains" "grep -q '^INVALID not on mains' $T/runs/t3/STATUS"
echo 1 > "$S/class/power_supply/AC0/online"

echo "3b. kernel command line without the parity options -> INVALID"
cp "$T/cmdline" "$T/cmdline.ok"
echo "BOOT_IMAGE=/boot/vmlinuz-test root=UUID=x ro module_blacklist=i915" > "$T/cmdline"
bash "$H/run-x86.sh" t3b "$K"
check "INVALID lacks the X2 blacklist" "grep -q '^INVALID kernel command line lacks module_blacklist=i915,nouveau' $T/runs/t3b/STATUS"
check "no cyclictest output" "[ ! -e $T/runs/t3b/cyclictest-hist.txt ]"
echo "BOOT_IMAGE=/boot/vmlinuz-test root=UUID=x ro module_blacklist=i915,nouveau" > "$T/cmdline"
bash "$H/run-x86.sh" t3b2 "$K"
check "INVALID lacks transparent_hugepage=never" "grep -q '^INVALID kernel command line lacks transparent_hugepage=never' $T/runs/t3b2/STATUS"
echo "BOOT_IMAGE=/boot/vmlinuz-test root=UUID=x ro module_blacklist=i915 transparent_hugepage=never" > "$T/cmdline"
bash "$H/run-x86.sh" t3b3 "$K"
check "INVALID with the pre-X2 command line" "grep -q '^INVALID kernel command line lacks module_blacklist=i915,nouveau' $T/runs/t3b3/STATUS"
cp "$T/cmdline.ok" "$T/cmdline"

echo "3c. nouveau loaded -> INVALID (X2)"
cp "$T/modules" "$T/modules.ok"
echo "nouveau 3121152 0 - Live 0x0000000000000000" >> "$T/modules"
bash "$H/run-x86.sh" t3c "$K"
check "INVALID nouveau is loaded" "grep -q '^INVALID nouveau is loaded' $T/runs/t3c/STATUS && grep -q '^nouveau_loaded=1' $T/runs/t3c/manifest.env"
check "no cyclictest output" "[ ! -e $T/runs/t3c/cyclictest-hist.txt ]"
cp "$T/modules.ok" "$T/modules"

echo "3d. kernel oopsed since boot (taint D) -> INVALID (X2)"
echo 128 > "$T/tainted"
bash "$H/run-x86.sh" t3d "$K"
check "INVALID oopsed since boot" "grep -q '^INVALID the kernel has oopsed since boot (tainted=128)' $T/runs/t3d/STATUS"
check "no cyclictest output" "[ ! -e $T/runs/t3d/cyclictest-hist.txt ]"
echo 0 > "$T/tainted"

echo "4. watchdog abort at 95 C"
echo 96000 > "$S/class/thermal/thermal_zone0/temp"
mkdir -p "$T/wd"; : > "$T/units/systemctl.log"
bash "$H/watchdog-x86.sh" "$T/wd/watchdog.csv" bench-unit-x; rc=$?
check "exit code 2" "[ $rc = 2 ]"
check "ABORT_TEMP logged" "grep -q ',ABORT_TEMP$' $T/wd/watchdog.csv && grep -q ABORT_ACTIONS_DONE $T/wd/watchdog.csv"
check "bench unit stopped" "grep -q 'stop --no-block bench-unit-x' $T/units/systemctl.log"
echo 45000 > "$S/class/thermal/thermal_zone0/temp"

echo "5. sequencer (kexec): rotation, retries, safety stop, STOP at round boundary"
G=$T/grub.cfg; U=$T/uname-now
{ echo "submenu 'Advanced options' \$menuentry_id_option 'gnulinux-advanced-1111-2222' {"
  for m in voluntary preempt rt; do
    echo "  menuentry 'Ubuntu, with Linux 6.12.105-$m-v2' \$menuentry_id_option 'gnulinux-6.12.105-$m-v2-advanced-1111-2222' {"
    printf '\tlinux\t/boot/vmlinuz-6.12.105-%s-v2 root=UUID=1111-2222 ro  module_blacklist=i915,nouveau transparent_hugepage=never \n' "$m"
    echo "  menuentry 'Ubuntu, with Linux 6.12.105-$m-v2 (recovery mode)' {"
    printf '\tlinux\t/boot/vmlinuz-6.12.105-%s-v2 root=UUID=1111-2222 ro recovery nomodeset dis_ucode_ldr  module_blacklist=i915,nouveau transparent_hugepage=never\n' "$m"
  done; } > "$G"
kx=$(X86_SEQ_DRY=1 X86_GRUB_CFG=$G bash "$H/kexec-into.sh" 6.12.105-rt-v2)
check "kexec-into: normal GRUB line, parity options, no recovery" "[ \"$kx\" = '[dry] kexec 6.12.105-rt-v2 cmdline: BOOT_IMAGE=/boot/vmlinuz-6.12.105-rt-v2 root=UUID=1111-2222 ro module_blacklist=i915,nouveau transparent_hugepage=never' ]"
check "kexec-into: unknown kernel refused" "! X86_SEQ_DRY=1 X86_GRUB_CFG=$G bash $H/kexec-into.sh 6.12.105-foo-v2 2>/dev/null"
# shellcheck disable=SC2016  # $1 / $@ belong to the generated stand-in, not to this script
printf '#!/bin/bash\nif [ "$1" = -r ]; then cat %s; else /bin/uname "$@"; fi\n' "$U" > "$SH/uname"; chmod +x "$SH/uname"
Q=$T/seq; mkdir -p "$Q"; touch "$Q/ACTIVE"
export X86_SEQ_STATE=$Q X86_SEQ_DRY=1 X86_GRUB_CFG=$G
seq_step() { echo "$1" > "$U"; X86_SEQ_FAKE_STATUS="$2" bash "$H/seq-x86.sh" > "$T/seq.out" 2>&1; tail -1 "$T/seq.out"; }
order=""
echo "6.12.105-voluntary-v2" > "$U"
for _ in 1 2 3 4 5 6; do   # boot the kernel the sequencer asked for, VALID each time
  out=$(seq_step "$(cat "$U")" VALID)
  next=$(echo "$out" | grep -o "kexec 6.12.105-[a-z]*-v2" | sed 's/kexec 6.12.105-//;s/-v2//')
  order="$order $next"; echo "6.12.105-$next-v2" > "$U"
done
check "rotation after p0: preempt rt | preempt rt voluntary | rt" "[ \"$order\" = ' preempt rt preempt rt voluntary rt' ]"
check "position counter 6" "[ \"\$(cat $Q/next)\" = 6 ]"
seq_step "6.12.105-rt-v2" "INVALID test" >/dev/null
check "INVALID repeats the position" "[ \"\$(cat $Q/next)\" = 6 ] && [ \"\$(cat $Q/retries)\" = 1 ] && grep -q 'repeating position 6' $Q/seq.log"
seq_step "6.12.105-voluntary-v2" VALID >/dev/null
check "wrong kernel booted -> asks for the right one once" "grep -q 'position 6 needs 6.12.105-rt-v2' $Q/seq.log"
seq_step "6.12.105-rt-v2" "ABORTED temperature reached 95 C" >/dev/null
check "ABORTED stops the sequence" "[ ! -e $Q/ACTIVE ] && grep -q 'SAFETY STOP' $Q/seq.log"
touch "$Q/ACTIVE"; echo 7 > "$Q/next"; echo 0 > "$Q/retries"; touch "$Q/STOP"
seq_step "6.12.105-voluntary-v2" VALID >/dev/null; seq_step "6.12.105-preempt-v2" VALID >/dev/null
check "STOP honoured only at the round boundary (after position 8)" "[ ! -e $Q/ACTIVE ] && [ \"\$(cat $Q/next)\" = 9 ] && grep -q 'STOP at round boundary' $Q/seq.log"

rm -rf "$T"
if [ $fail = 0 ]; then echo "ALL X86 HARNESS TESTS PASSED"; else echo "SOME TESTS FAILED"; exit 1; fi
