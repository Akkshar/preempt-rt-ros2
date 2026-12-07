#!/usr/bin/env bash
# Start the x86 rounds (paper/x86-replication-plan.md) only when everything they depend on is right.
# Run on the laptop's Ubuntu:
#   sudo bash /opt/rtstudy/repo/setup/x86-start-seq.sh            (checks, then starts)
#   sudo bash /opt/rtstudy/repo/setup/x86-start-seq.sh --check    (checks only)
#   sudo bash /opt/rtstudy/repo/setup/x86-start-seq.sh --fresh    (new sequence from position 0)
# Kernels are switched with kexec (deviation 2026-11-22: this ASUS firmware does not keep "ubuntu"
# first in its boot order), so the firmware boot order no longer matters. Checks: kexec is
# installed; every study kernel has a GRUB linux line with the kernel-parity options (kexec-into.sh
# copies it); the running kernel's command line has them; the parameters are FROZEN; position and
# mains. Then it sets $STATE/ACTIVE and starts position's kernel with kexec.
set -euo pipefail
H=/opt/rtstudy/harness-x86
STATE=/var/lib/rtstudy-x86/seq
# shellcheck source=../harness/x86/params-x86.env
. "$H/params-x86.env"
bad=0
ok()   { echo "ok    $*"; }
fail() { echo "FAIL  $*"; bad=1; }
[[ $EUID -eq 0 ]] || { echo "run with sudo"; exit 1; }

command -v kexec >/dev/null && ok "kexec installed ($(kexec --version 2>&1 | head -1))" || fail "kexec-tools not installed"
[[ -x "$H/kexec-into.sh" ]] && ok "kexec-into.sh present" || fail "$H/kexec-into.sh missing"
for m in $KERNELS; do
  rel="${KERNEL_VERSION}-$m${KERNEL_RELEASE_SUFFIX}"
  if grep -E "^[[:space:]]*linux[[:space:]]+/boot/vmlinuz-$rel " /boot/grub/grub.cfg | grep -q -- "$REQUIRED_CMDLINE" \
     && [[ -r "/boot/vmlinuz-$rel" && -r "/boot/initrd.img-$rel" ]]; then
    ok "$rel: kernel, initrd and GRUB line with '$REQUIRED_CMDLINE'"
  else fail "$rel: kernel/initrd missing or no GRUB line with '$REQUIRED_CMDLINE' (re-run setup/x86-setup.sh)"; fi
done
for tok in $REQUIRED_CMDLINE; do
  [[ " $(cat /proc/cmdline) " == *" $tok "* ]] && ok "running kernel has $tok" || fail "running kernel lacks $tok (reboot first)"
done
[[ "$PARAMS_STATUS" == FROZEN* ]] && ok "params $PARAMS_STATUS" || fail "params-x86.env is $PARAMS_STATUS, not FROZEN"
[[ -e "$STATE/ACTIVE" ]] && fail "a sequence is already ACTIVE ($STATE/ACTIVE)"
# Leftover state from an earlier sequence (seq-x86.sh removes only ACTIVE/STOP when it finishes).
read -ra K <<< "$KERNELS"; total=$(( ROUNDS * ${#K[@]} ))
if [[ "${1:-}" == --fresh ]]; then rm -f "$STATE/next" "$STATE/retries"; ok "--fresh: position reset to 0"; fi
pos=$(cat "$STATE/next" 2>/dev/null || echo 0)
echo "info  sequence position $pos of $total, retries $(cat "$STATE/retries" 2>/dev/null || echo 0)"
(( pos < total )) || fail "position $pos >= $total: the previous sequence is complete (use --fresh to start a new one)"
on_ac=0; for p in /sys/class/power_supply/*; do
  [[ "$(cat "$p/type" 2>/dev/null)" == Mains && "$(cat "$p/online" 2>/dev/null)" == 1 ]] && on_ac=1
done
(( on_ac )) && ok "on mains power" || fail "not on mains power"

if (( bad )); then echo "NOT STARTED: fix the FAIL lines above."; exit 1; fi
[[ "${1:-}" == --check ]] && { echo "all checks passed (--check: not started)"; exit 0; }
mkdir -p "$STATE"; rm -f "$STATE/boot_tries" "$STATE/STOP"
grub-editenv /boot/grub/grubenv unset next_entry   # no stale GRUB one-shot
n=${#K[@]}; first="${KERNEL_VERSION}-${K[$(( (pos / n + pos % n) % n ))]}${KERNEL_RELEASE_SUFFIX}"
touch "$STATE/ACTIVE"
echo "starting position $pos: kexec into $first; the rounds run by themselves (about 13 h)."
echo "Do not use the laptop meanwhile."
sync
if ! "$H/kexec-into.sh" "$first"; then
  rm -f "$STATE/ACTIVE"; kexec -u 2>/dev/null || true; sync
  echo "NOT STARTED: kexec into $first failed (ACTIVE removed; nothing will run at the next boot)"
  exit 1
fi
