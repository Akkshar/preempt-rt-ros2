#!/bin/bash
# WSL test of watchdog.sh with deviation D4 (PMIC rails -> pmic.csv). Fake sysfs and shims for
# vcgencmd / i2ctransfer / systemctl; never touches real hardware. Run: bash harness/tests/test-watchdog-pmic.sh
set -u
REPO="$(cd "$(dirname "$0")/../.." && pwd)"
T=$(mktemp -d); trap 'rm -rf "$T"' EXIT
FAILS=0
check() { if eval "$2"; then echo "ok   $1"; else echo "FAIL $1"; FAILS=$((FAILS + 1)); fi; }

mkdir -p "$T/h" "$T/bin" "$T/sys/zone" "$T/sys/fan" "$T/run"
sed -e "s#/sys/class/thermal/thermal_zone0#$T/sys/zone#; s#/sys/class/thermal/cooling_device0#$T/sys/fan#; s#/sys/class/hwmon/hwmon\*#$T/sys/nohwmon*#" \
  "$REPO/harness/watchdog.sh" > "$T/h/watchdog.sh"
printf 'ABORT_TEMP_C=85\nWATCHDOG_PERIOD_S=0.2\nFAN_STATE_COOLED=4\n' > "$T/h/params.env"
echo 50000 > "$T/sys/zone/temp"; echo enabled > "$T/sys/zone/mode"; echo 4 > "$T/sys/fan/cur_state"
cat > "$T/bin/vcgencmd" <<EOF
#!/bin/bash
case "\$1" in
  get_throttled) echo throttled=0x0 ;;
  measure_clock) echo "frequency(0)=2400000000" ;;
  pmic_read_adc)
    n=\$(cat "$T/pmic_calls" 2>/dev/null || echo 0); echo \$((n + 1)) > "$T/pmic_calls"
    [ "\$n" = 2 ] && exit 1     # the 3rd read fails: the watchdog must carry on
    printf '     3V3_SYS_A current(1)=0.27033260A\n   VDD_CORE_A current(7)=1.01802000A\n   3V3_SYS_V volt(9)=3.31096100V\n  VDD_CORE_V volt(15)=0.83272210V\n     EXT5V_V volt(24)=5.08128000V\n' ;;
esac
EOF
printf '#!/bin/bash\nexit 1\n' > "$T/bin/i2ctransfer"     # gauge absent, as now
printf '#!/bin/bash\nexit 0\n' > "$T/bin/systemctl"
chmod +x "$T/bin/"* "$T/h/watchdog.sh"

PATH="$T/bin:$PATH" timeout 2 bash "$T/h/watchdog.sh" "$T/run/watchdog.csv" fake-unit
rc=$?
check "watchdog ran until stopped (timeout rc 124, not an error exit)" "[ $rc = 124 ]"
check "watchdog.csv has samples" "[ \$(wc -l < '$T/run/watchdog.csv') -ge 5 ]"
check "pmic.csv header from the first reading" "head -1 '$T/run/pmic.csv' | grep -qx 't_wall_ns,3V3_SYS_A,VDD_CORE_A,3V3_SYS_V,VDD_CORE_V,EXT5V_V'"
check "pmic.csv rows have 6 fields" "awk -F, 'NR>1 && NF!=6{bad=1} END{exit bad}' '$T/run/pmic.csv'"
n_wd=$(( $(wc -l < "$T/run/watchdog.csv") - 1 )); n_pm=$(( $(wc -l < "$T/run/pmic.csv") - 1 ))
check "one failed PMIC read skipped, rest logged ($n_pm of $n_wd)" "[ $n_pm -eq $((n_wd - 1)) ] || [ $n_pm -eq $((n_wd - 2)) ]"
check "values parsed as numbers" "sed -n 2p '$T/run/pmic.csv' | grep -q ',0.27033260,1.01802000,3.31096100,0.83272210,5.08128000$'"
check "thermal zone re-enabled on exit" "grep -qx enabled '$T/sys/zone/mode'"
echo "FAILURES: $FAILS"; exit $((FAILS > 0))
