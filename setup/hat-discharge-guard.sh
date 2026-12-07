#!/usr/bin/env bash
# Unattended discharge watch on UPS HAT battery power: logs the HAT (status, VBUS, pack, cells
# V1-V4) and the Pi's 5 V input every PERIOD seconds, and powers the Pi off cleanly when
#   - any cell < CELL_MIN_MV, or
#   - the cell spread > SPREAD_MAX_MV, or
#   - MAX_S seconds have passed, or
#   - the HAT cannot be read for FAIL_MAX consecutive polls.
# Read-only on the HAT (i2ctransfer reads only; never writes 0x01). Runs as root:
#   sudo systemd-run --unit=hat-discharge-guard --collect /path/hat-discharge-guard.sh <out.csv> [max_s]
set -euo pipefail
OUT="${1:?usage: hat-discharge-guard.sh <out.csv> [max_s]}"
MAX_S="${2:-14400}"
PERIOD="${PERIOD:-30}"
CELL_MIN_MV=3600
SPREAD_MAX_MV=100
FAIL_MAX=10
POWEROFF="${POWEROFF:-systemctl poweroff}"   # overridable for testing

u16() { echo $(( $1 | ($2 << 8) )); }
s16() { local v=$(( $1 | ($2 << 8) )); if (( v >= 32768 )); then v=$(( v - 65536 )); fi; echo "$v"; }
rd() { i2ctransfer -y 1 w1@0x2d "$1" "r$2"; }

stop_with() {  # $1 = reason
  echo "# $(date -Is) STOP: $1 -> clean poweroff" >> "$OUT"
  sync
  $POWEROFF
  exit 0
}

[[ -e "$OUT" ]] || echo "t_wall,elapsed_s,status_hex,vbus_mV,pack_mV,pack_mA,pct,cell1_mV,cell2_mV,cell3_mV,cell4_mV,spread_mV,ext5v_V,throttled" > "$OUT"
echo "# $(date -Is) start: limits cell<${CELL_MIN_MV} mV, spread>${SPREAD_MAX_MV} mV, ${MAX_S} s, ${FAIL_MAX} failed reads" >> "$OUT"
start=$(date +%s); fails=0
while :; do
  el=$(( $(date +%s) - start ))
  if (( el >= MAX_S )); then stop_with "time limit ${MAX_S} s reached"; fi
  if ! st=$(rd 0x02 1 2>/dev/null) || ! vb=$(rd 0x10 2 2>/dev/null) \
     || ! pk=$(rd 0x20 6 2>/dev/null) || ! ce=$(rd 0x30 8 2>/dev/null); then
    fails=$(( fails + 1 ))
    echo "$(date -Is),$el,,,,,,,,,,,,I2C_READ_FAILED_$fails" >> "$OUT"
    if (( fails >= FAIL_MAX )); then stop_with "HAT unreadable for ${FAIL_MAX} polls"; fi
    sleep "$PERIOD"; continue
  fi
  fails=0
  read -r -a V <<< "$vb"; read -r -a P <<< "$pk"; read -r -a C <<< "$ce"
  c=( "$(u16 "${C[0]}" "${C[1]}")" "$(u16 "${C[2]}" "${C[3]}")" "$(u16 "${C[4]}" "${C[5]}")" "$(u16 "${C[6]}" "${C[7]}")" )
  hi=${c[0]}; lo=${c[0]}
  for x in "${c[@]}"; do
    if (( x > hi )); then hi=$x; fi
    if (( x < lo )); then lo=$x; fi
  done
  e5=$(vcgencmd pmic_read_adc EXT5V_V 2>/dev/null | sed -n 's/.*=\([0-9.]*\)V/\1/p' || true)
  thr=$(vcgencmd get_throttled 2>/dev/null | cut -d= -f2 || true)
  printf '%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s\n' "$(date -Is)" "$el" "$st" \
    "$(u16 "${V[0]}" "${V[1]}")" "$(u16 "${P[0]}" "${P[1]}")" "$(s16 "${P[2]}" "${P[3]}")" \
    "$(u16 "${P[4]}" "${P[5]}")" "${c[@]}" "$(( hi - lo ))" "$e5" "$thr" >> "$OUT"
  if (( lo < CELL_MIN_MV )); then stop_with "cell at ${lo} mV < ${CELL_MIN_MV} mV"; fi
  if (( hi - lo > SPREAD_MAX_MV )); then stop_with "spread $(( hi - lo )) mV > ${SPREAD_MAX_MV} mV"; fi
  sleep "$PERIOD"
done
