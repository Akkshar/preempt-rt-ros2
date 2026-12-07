#!/usr/bin/env bash
# Boot-time sequencer for the x86 rounds (paper/x86-replication-plan.md). Started at every boot by
# rtx86-seq.service; does nothing unless $STATE/ACTIVE exists.
#
# One run per boot: wait SETTLE_AFTER_BOOT_S, check that the running kernel is the one this position
# needs (if not, start it once more), run run-x86.sh in its own unit, then start the next kernel
# with kexec (kexec-into.sh: clean service shutdown, no firmware restart; deviation 2026-11-22,
# because this ASUS firmware does not keep "ubuntu" first in its boot order). Rounds of three,
# order rotated each round:
#   round 1: voluntary preempt rt | round 2: preempt rt voluntary | round 3: rt voluntary preempt | ...
# An INVALID run is repeated in place (up to MAX_RETRIES_PER_POSITION), so every round stays complete.
# An ABORTED run (temperature) stops the sequence. $STATE/STOP ends it at the next round boundary.
#
#   start:  sudo bash /opt/rtstudy/repo/setup/x86-start-seq.sh   (checks, then sets ACTIVE and
#           starts position 0's kernel with kexec)
#   stop:   sudo touch /var/lib/rtstudy-x86/seq/STOP     (takes effect after the current round)
set -euo pipefail

HERE="$(cd "$(dirname "$0")" && pwd)"
# shellcheck source=params-x86.env
. "$HERE/params-x86.env"
STATE="${X86_SEQ_STATE:-/var/lib/rtstudy-x86/seq}"
DRY="${X86_SEQ_DRY:-0}"   # 1 = tests: print the kexec instead of doing it
LOG="$STATE/seq.log"
mkdir -p "$STATE"
log() { echo "$(date -Is) $*" | tee -a "$LOG"; }

[[ -e "$STATE/ACTIVE" ]] || exit 0
read -ra K <<< "$KERNELS"
TOTAL=$(( ROUNDS * ${#K[@]} ))

# Position p (0-based) -> kernel model: round r = p / n, slot s = p % n, order rotated by r.
model_at() { local p=$1 n=${#K[@]}; echo "${K[$(( (p / n + p % n) % n ))]}"; }
release_of() { echo "${KERNEL_VERSION}-$1${KERNEL_RELEASE_SUFFIX}"; }

boot_into() {  # release: start it with kexec (never through the firmware)
  if [[ "$DRY" == 1 ]]; then log "$("$HERE/kexec-into.sh" "$1" 2>&1)"; exit 0; fi
  log "starting $1 with kexec"
  "$HERE/kexec-into.sh" "$1" >> "$LOG" 2>&1 || { log "kexec into $1 failed: stopping"; finish; }
  exit 0
}
finish() {
  log "sequence finished at position $(cat "$STATE/next" 2>/dev/null || echo 0) of $TOTAL"
  rm -f "$STATE/ACTIVE" "$STATE/STOP"
  [[ "$DRY" == 1 ]] && exit 0
  grub-set-default 0
  # Hand the results over without another trip: copy every run and the sequencer state to the USB
  # stick (label UBUNTU-SERV) if it is plugged in, then restart into Windows.
  local m=/mnt/rtx86-stick d win
  mkdir -p "$m"
  if mount /dev/disk/by-label/UBUNTU-SERV "$m" 2>/dev/null; then
    d="$m/rtx86/logs/x86-sequence-$(date +%Y%m%dT%H%M%S)"; mkdir -p "$d"
    cp -r "${X86_RUNS_ROOT:-/var/lib/rtstudy-x86/runs}" "$d/" 2>/dev/null || log "copy to the stick incomplete"
    cp "$STATE"/*.log "$STATE"/*.env "$STATE/next" "$d/" 2>/dev/null || true
    sync; umount "$m" || true; log "results copied to the stick: $d"
  else
    log "stick not found: results stay in ${X86_RUNS_ROOT:-/var/lib/rtstudy-x86/runs}"
  fi
  # Back to Windows. A GRUB one-shot only if the firmware will start GRUB next (BootNext, else the
  # first active BootOrder entry is ubuntu); otherwise the firmware starts Windows by itself, and a
  # one-shot GRUB never reads would linger in grubenv.
  local out nxt first
  out=$(efibootmgr 2>/dev/null || true)
  nxt=$(sed -n 's/^BootNext: \([0-9A-Fa-f]\{4\}\).*/\1/p' <<<"$out")
  first=${nxt:-$(sed -n 's/^BootOrder: \([0-9A-Fa-f]\{4\}\).*/\1/p' <<<"$out")}
  win=$(grep -o "osprober-efi-[0-9A-Za-z-]*" "${X86_GRUB_CFG:-/boot/grub/grub.cfg}" | head -1 || true)
  if [[ -n "$first" ]] && grep -qE "^Boot${first}\* ubuntu" <<<"$out" && [[ -n "$win" ]]; then
    grub-reboot "$win" || true
  fi
  log "rebooting (firmware boot order: $(sed -n 's/^BootOrder: //p' <<<"$out"))"
  systemctl reboot
  exit 0
}

pos=$(cat "$STATE/next" 2>/dev/null || echo 0)
retries=$(cat "$STATE/retries" 2>/dev/null || echo 0)
(( pos >= TOTAL )) && finish
if [[ -e "$STATE/STOP" ]] && (( pos % ${#K[@]} == 0 )); then log "STOP at round boundary"; finish; fi

want=$(release_of "$(model_at "$pos")")
if [[ "$(uname -r)" != "$want" ]]; then
  tries=$(cat "$STATE/boot_tries" 2>/dev/null || echo 0)
  if (( tries >= 1 )); then log "still on $(uname -r), wanted $want after a retry boot: stopping"; finish; fi
  echo $(( tries + 1 )) > "$STATE/boot_tries"
  log "position $pos needs $want, running $(uname -r)"
  boot_into "$want"
fi
rm -f "$STATE/boot_tries"

log "position $pos (round $(( pos / ${#K[@]} + 1 ))), kernel $want: settling ${SETTLE_AFTER_BOOT_S}s"
[[ "$DRY" == 1 ]] || printf '\n*** RTX86 run %d of %d (%s) - do not touch ***\n' "$(( pos + 1 ))" "$TOTAL" "$want" > /dev/tty1 2>/dev/null || true
sleep "$SETTLE_AFTER_BOOT_S"
run_id="x86-$(model_at "$pos")-r$(printf '%02d' $(( pos / ${#K[@]} + 1 )))-p${pos}-$(date -u +%Y%m%dT%H%M%SZ)"
if [[ "$DRY" == 1 && -n "${X86_SEQ_FAKE_STATUS:-}" ]]; then
  mkdir -p "${X86_RUNS_ROOT:-/var/lib/rtstudy-x86/runs}/$run_id"
  echo "$X86_SEQ_FAKE_STATUS" > "${X86_RUNS_ROOT:-/var/lib/rtstudy-x86/runs}/$run_id/STATUS"
else
  systemd-run --unit="rtx86-$run_id" --wait --collect --quiet "$HERE/run-x86.sh" "$run_id" "$want" || true
fi
status=$(cat "${X86_RUNS_ROOT:-/var/lib/rtstudy-x86/runs}/$run_id/STATUS" 2>/dev/null || echo "MISSING")
log "$run_id: $status"

case "$status" in
  ABORTED*) log "SAFETY STOP: aborted run"; finish ;;
  VALID) pos=$(( pos + 1 )); retries=0 ;;
  *) if (( retries < MAX_RETRIES_PER_POSITION )); then retries=$(( retries + 1 )); log "repeating position $pos (retry $retries)"
     else log "position $pos failed $(( retries + 1 )) times: stopping"; finish; fi ;;
esac
echo "$pos" > "$STATE/next"; echo "$retries" > "$STATE/retries"
(( pos >= TOTAL )) && finish
if [[ -e "$STATE/STOP" ]] && (( pos % ${#K[@]} == 0 )); then log "STOP at round boundary"; finish; fi
boot_into "$(release_of "$(model_at "$pos")")"
