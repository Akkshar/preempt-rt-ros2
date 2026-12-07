#!/usr/bin/env bash
# Boot-time final check (armed by setup/x86-final.sh / x86-restart.sh). Up to 2 attempts (an
# interrupted boot does not use one up). 1) The kexec into the kernel it was told to (EXPECT)
# worked, so the sequencer's kexec switching works. 2) One check run with the FROZEN parameters but 60 s phases is VALID and
# never reached the abort temperature (turbo off; throttle counts are logged). If both pass:
# x86-start-seq.sh starts the 10 rounds (it checks kexec, kernels, cmdline, FROZEN params, mains
# and kexecs into position 0's kernel). If not: the result is written to the stick and the laptop stays idle at login.
set -uo pipefail
C=/var/lib/rtstudy-x86/check
[[ -e "$C/PENDING" ]] || exit 0
n=$(( $(cat "$C/attempts" 2>/dev/null || echo 0) + 1 )); echo "$n" > "$C/attempts"
if (( n > 2 )); then rm -f "$C/PENDING"; exit 0; fi
LOG="$C/check.log"
log() { echo "$(date -Is) $*" | tee -a "$LOG"; }
# Visible without touching the laptop: a banner on the login console (tty1).
banner() { printf '\n\n*** %s ***\n\n' "$*" > /dev/tty1 2>/dev/null || true; }
M=/mnt/rtx86-stick
to_stick() {
  mkdir -p "$M"
  if mount /dev/disk/by-label/UBUNTU-SERV "$M" 2>>"$LOG"; then
    local d; d="$M/rtx86/logs/final-check-$(date +%Y%m%dT%H%M%S)"; mkdir -p "$d"
    cp -r "$C" "$d/" 2>/dev/null; [[ -n "${R:-}" ]] && cp -r "$R" "$d/" 2>/dev/null
    journalctl -b --no-pager -o short-iso-precise > "$d/journal-this-boot.txt" 2>/dev/null
    sync; umount "$M"
  fi
}
H=/opt/rtstudy/harness-x86
# shellcheck source=../harness/x86/params-x86.env
. "$H/params-x86.env"
want=$(cat "$C/EXPECT")
log "attempt $n: running $(uname -r), expected $want"
if [[ -e "$C/boot_ok" ]]; then
  log "kernel switch already verified in an earlier attempt"
elif [[ "$(uname -r)" != "$want" ]]; then
  log "FAIL: not running the expected kernel; the sequencer cannot work this way. Not started."
  banner "RTX86 CHECK FAILED: wrong kernel after the switch - nothing will run"
  rm -f "$C/PENDING"; to_stick; exit 0
else
  : > "$C/boot_ok"
fi
log "ok: kernel switch works; settling ${SETTLE_AFTER_BOOT_S}s"
sleep "$SETTLE_AFTER_BOOT_S"
K=/opt/rtstudy/harness-x86-check
rm -rf "$K"; cp -r "$H" "$K"
sed -i 's/^PHASE_DURATION_S=.*/PHASE_DURATION_S=60/' "$K/params-x86.env"   # only the duration differs
ID="check-x86-$(date +%Y%m%dT%H%M%S)"; R=/var/lib/rtstudy-x86/runs/$ID
systemd-run --unit="rtx86-$ID" --wait --collect "$K/run-x86.sh" "$ID" "$(uname -r)"
st=$(cat "$R/STATUS" 2>/dev/null || echo MISSING)
maxt=$(awk -F, 'NR>1 && $2!="" {if ($2>m) m=$2} END {print m+0}' "$R/watchdog.csv" 2>/dev/null)
thr0=$(sed -n 's/^throttle_total_before=//p' "$R/manifest.env"); thr1=$(sed -n 's/^throttle_total_after=//p' "$R/manifest.env")
banner "RTX86 check: kernel switch ok, check run finished"
log "check run $ID: STATUS=$st, max package temp ${maxt} mC, core throttle events ${thr0:-?} -> ${thr1:-?}, no_turbo_during_run=$(sed -n 's/^no_turbo_during_run=//p' "$R/manifest.env")"
rm -f "$C/PENDING"
if [[ "$st" != VALID ]] || (( maxt >= ABORT_TEMP_C * 1000 )); then
  log "FAIL: check run not VALID or reached ${ABORT_TEMP_C} C. Not started."
  banner "RTX86 CHECK FAILED: check run $st - nothing will run"
  to_stick; exit 0
fi
# Throttle counts are recorded per run (manifest, watchdog), not a gate, as in the study's rules.
log "ok: check run clean. Starting the rounds."
banner "RTX86 CHECK OK: starting the 30 runs (about 13 h) - do not touch"
to_stick
bash /opt/rtstudy/repo/setup/x86-start-seq.sh --fresh >> "$LOG" 2>&1 \
  || { log "x86-start-seq.sh did not start the rounds: see check.log"; banner "RTX86 CHECK FAILED: the rounds did not start - nothing will run"; to_stick; }
