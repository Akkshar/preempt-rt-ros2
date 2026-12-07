#!/usr/bin/env bash
# Power-integrity test on UPS HAT power: study stress profile + full-speed NVMe read, logging the
# Pi's 5 V input (EXT5V), firmware throttle flags, SoC temperature and the HAT's pack/cell readings
# once per second. Stops early at the first "currently under-voltage" flag (bit 0), any cell
# below CELL_MIN_MV, or the SoC above TEMP_MAX_C. Read-only on the HAT and the NVMe.
#   usage: sudo hat-load-test.sh <out.csv> [duration_s]
set -euo pipefail
OUT="${1:?usage: hat-load-test.sh <out.csv> [duration_s]}"
DUR="${2:-300}"
CELL_MIN_MV=3500
TEMP_MAX_C=80
STRESS=(--cpu 4 --cpu-load 100 --cpu-method matrixprod --vm 1 --vm-bytes 256M
        --iomix 1 --temp-path /var/tmp --metrics-brief)

u16() { echo $(( $1 | ($2 << 8) )); }
s16() { local v=$(( $1 | ($2 << 8) )); if (( v >= 32768 )); then v=$(( v - 65536 )); fi; echo "$v"; }

LOAD_PIDS=()
stop_load() { for p in "${LOAD_PIDS[@]}"; do kill "$p" 2>/dev/null || true; done; wait 2>/dev/null || true; }
trap stop_load EXIT

echo "t_s,ext5v_V,throttled,temp_mC,arm_hz,pack_mV,pack_mA,cell1_mV,cell2_mV,cell3_mV,cell4_mV,event" > "$OUT"
log_row() {  # $1 = t_s, $2 = event
  local e5 thr tmp arm pk ce P C
  e5=$(vcgencmd pmic_read_adc EXT5V_V | sed -n 's/.*=\([0-9.]*\)V/\1/p')
  thr=$(vcgencmd get_throttled | cut -d= -f2)
  tmp=$(cat /sys/class/thermal/thermal_zone0/temp)
  arm=$(vcgencmd measure_clock arm | cut -d= -f2)
  if pk=$(i2ctransfer -y 1 w1@0x2d 0x20 r4 2>/dev/null) && ce=$(i2ctransfer -y 1 w1@0x2d 0x30 r8 2>/dev/null); then
    read -r -a P <<< "$pk"; read -r -a C <<< "$ce"
    CELLS="$(u16 "${C[0]}" "${C[1]}"),$(u16 "${C[2]}" "${C[3]}"),$(u16 "${C[4]}" "${C[5]}"),$(u16 "${C[6]}" "${C[7]}")"
    PACK="$(u16 "${P[0]}" "${P[1]}"),$(s16 "${P[2]}" "${P[3]}")"
  else
    CELLS=",,,"; PACK=","
  fi
  THR=$thr; TMP=$tmp
  echo "$1,$e5,$thr,$tmp,$arm,$PACK,$CELLS,$2" >> "$OUT"
}

log_row 0 baseline
for i in 1 2 3 4 5; do sleep 1; log_row "-$i" baseline; done
stress-ng "${STRESS[@]}" --timeout "$(( DUR + 30 ))s" > "${OUT%.csv}-stress.txt" 2>&1 & LOAD_PIDS+=($!)
timeout "$DUR" dd if=/dev/nvme0n1 of=/dev/null bs=4M status=none & LOAD_PIDS+=($!)
start=$(date +%s); reason="completed ${DUR}s"
while (( $(date +%s) - start < DUR )); do
  t=$(( $(date +%s) - start ))
  log_row "$t" load
  if (( THR & 0x1 )); then reason="STOPPED: under-voltage now (throttled=$THR) at ${t}s"; break; fi
  if (( TMP > TEMP_MAX_C * 1000 )); then reason="STOPPED: SoC above ${TEMP_MAX_C} C at ${t}s"; break; fi
  IFS=, read -r c1 c2 c3 c4 <<< "$CELLS"
  for c in $c1 $c2 $c3 $c4; do
    if [[ -n "$c" ]] && (( c < CELL_MIN_MV )); then reason="STOPPED: cell below ${CELL_MIN_MV} mV at ${t}s"; break 2; fi
  done
  sleep 1
done
stop_load; trap - EXIT
for i in 1 2 3 4 5; do sleep 1; log_row "+$i" after; done
{
  echo "# $reason"
  echo "# undervoltage kernel messages this boot: $(journalctl -k -b --no-pager | grep -c 'Undervoltage detected')"
  echo "# nvme 'controller is down' this boot: $(journalctl -k -b --no-pager | grep -c 'controller is down')"
  echo "DONE $reason"
} >> "$OUT"
