# shellcheck shell=bash
# shellcheck disable=SC2034  # the path variables are used by the scripts that source this file
# Sysfs lookups shared by run-x86.sh and watchdog-x86.sh. Sourced, not run. Expects SYS (normally
# /sys). Paths are found by name, not by number, because numbering depends on the hardware present.

# CPU package temperature: the x86_pkg_temp thermal zone, else coretemp's "Package id 0" input.
PKG_TEMP=""
for z in "$SYS"/class/thermal/thermal_zone*; do
  [[ "$(cat "$z/type" 2>/dev/null)" == x86_pkg_temp ]] && { PKG_TEMP="$z/temp"; break; }
done
if [[ -z "$PKG_TEMP" ]]; then
  for h in "$SYS"/class/hwmon/hwmon*; do
    [[ "$(cat "$h/name" 2>/dev/null)" == coretemp ]] || continue
    for l in "$h"/temp*_label; do
      [[ "$(cat "$l" 2>/dev/null)" == "Package id 0" ]] && { PKG_TEMP="${l%_label}_input"; break 2; }
    done
  done
fi

# RAPL energy counters (microjoules, wrap at max_energy_range_uj; the analysis unwraps them).
RAPL_PKG=""; RAPL_PSYS=""
for d in "$SYS"/class/powercap/intel-rapl:*; do
  case "$(cat "$d/name" 2>/dev/null)" in
    package-0) RAPL_PKG="$d/energy_uj" ;;
    psys)      RAPL_PSYS="$d/energy_uj" ;;
  esac
done
PKG_THR="$SYS/devices/system/cpu/cpu0/thermal_throttle/package_throttle_count"

AC=""
for p in "$SYS"/class/power_supply/*; do
  [[ "$(cat "$p/type" 2>/dev/null)" == Mains ]] && { AC="$p/online"; break; }
done

rd() { [[ -n "$1" && -r "$1" ]] && cat "$1" 2>/dev/null || echo ""; }
pkg_temp_mC() { rd "$PKG_TEMP"; }
ac_online() { rd "$AC"; }

freq_stats() {  # -> "<mean kHz> <min kHz>" over online CPUs
  local f n=0 sum=0 min=""
  for f in "$SYS"/devices/system/cpu/cpu[0-9]*/cpufreq/scaling_cur_freq; do
    [[ -r "$f" ]] || continue
    local v; v=$(cat "$f")
    sum=$(( sum + v )); n=$(( n + 1 ))
    if [[ -z "$min" ]] || (( v < min )); then min=$v; fi
  done
  if (( n > 0 )); then echo "$(( sum / n )) $min"; else echo " "; fi
}

throttle_total() {  # sum of per-core thermal throttle events since boot
  local f sum=0
  for f in "$SYS"/devices/system/cpu/cpu[0-9]*/thermal_throttle/core_throttle_count; do
    [[ -r "$f" ]] && sum=$(( sum + $(cat "$f") ))
  done
  echo "$sum"
}
