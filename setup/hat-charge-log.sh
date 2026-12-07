#!/usr/bin/env bash
# Supervised UPS HAT (E) charge logger. Runs on the Pi as the login user (no sudo:
# /dev/i2c-1 is group dialout). Read-only on the HAT: only i2ctransfer reads, never a write
# to a control register (writing 0x55 to 0x01 cuts power).
#   usage: hat-charge-log.sh <out.csv> [period_s]
# Every period it logs status (0x02), VBUS (0x10), pack (0x20) and cells V1-V4 (0x30), and
# appends ALERT=STOP when any cell >= CELL_STOP_MV or the cell spread > SPREAD_STOP_MV.
# The person at the HAT unplugs the charger on STOP; the script does not act on the HAT.
set -euo pipefail
OUT="${1:?usage: hat-charge-log.sh <out.csv> [period_s]}"
PERIOD="${2:-5}"
CELL_STOP_MV=4200
SPREAD_STOP_MV=100

u16() { echo $(( $1 | ($2 << 8) )); }
s16() { local v=$(( $1 | ($2 << 8) )); if (( v >= 32768 )); then v=$(( v - 65536 )); fi; echo "$v"; }
rd() { i2ctransfer -y 1 w1@0x2d "$1" "r$2"; }

[[ -e "$OUT" ]] || echo "t_wall,status_hex,vbus_mV,vbus_mA,pack_mV,pack_mA,pct,cell1_mV,cell2_mV,cell3_mV,cell4_mV,spread_mV,alert" > "$OUT"
while :; do
  t=$(date -Is)
  if ! st=$(rd 0x02 1 2>/dev/null) || ! vb=$(rd 0x10 4 2>/dev/null) \
     || ! pk=$(rd 0x20 6 2>/dev/null) || ! ce=$(rd 0x30 8 2>/dev/null); then
    echo "$t,,,,,,,,,,,,I2C_READ_FAILED" >> "$OUT"; sleep "$PERIOD"; continue
  fi
  read -r -a V <<< "$vb"; read -r -a P <<< "$pk"; read -r -a C <<< "$ce"
  c=( "$(u16 "${C[0]}" "${C[1]}")" "$(u16 "${C[2]}" "${C[3]}")" "$(u16 "${C[4]}" "${C[5]}")" "$(u16 "${C[6]}" "${C[7]}")" )
  hi=${c[0]}; lo=${c[0]}
  for x in "${c[@]}"; do
    if (( x > hi )); then hi=$x; fi
    if (( x < lo )); then lo=$x; fi
  done
  alert=""
  if (( hi >= CELL_STOP_MV )); then alert="STOP cell>=${CELL_STOP_MV}mV"; fi
  if (( hi - lo > SPREAD_STOP_MV )); then alert="${alert:+$alert; }STOP spread>${SPREAD_STOP_MV}mV"; fi
  printf '%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s\n' "$t" "$st" \
    "$(u16 "${V[0]}" "${V[1]}")" "$(u16 "${V[2]}" "${V[3]}")" \
    "$(u16 "${P[0]}" "${P[1]}")" "$(s16 "${P[2]}" "${P[3]}")" "$(u16 "${P[4]}" "${P[5]}")" \
    "${c[@]}" "$(( hi - lo ))" "$alert" >> "$OUT"
  sleep "$PERIOD"
done
