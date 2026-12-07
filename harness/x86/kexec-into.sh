#!/usr/bin/env bash
# Start another installed kernel directly from the running Linux with kexec: a clean systemd
# shutdown of services, then a jump into the new kernel, with no firmware restart in between.
# Used by seq-x86.sh between runs and by the start/check scripts (deviation 2026-11-22: this ASUS
# firmware does not keep "ubuntu" first in its boot order, so firmware reboots are not reliable).
#   kexec-into.sh <release>          e.g. 6.12.105-rt-v2
# The command line is the one GRUB would use for that kernel's normal (non-recovery) entry, taken
# from grub.cfg, so kexec boots and GRUB boots get identical /proc/cmdline.
# X86_SEQ_DRY=1: print what would be done, change nothing (tests). X86_GRUB_CFG overrides grub.cfg.
set -euo pipefail
REL="${1:?usage: kexec-into.sh <release>}"
CFG="${X86_GRUB_CFG:-/boot/grub/grub.cfg}"
IMG="/boot/vmlinuz-$REL"; IRD="/boot/initrd.img-$REL"
# First normal entry for this kernel: "linux /boot/vmlinuz-<rel> <args>" without "recovery".
ARGS=$(grep -E "^[[:space:]]*linux[[:space:]]+/boot/vmlinuz-${REL//./\\.}[[:space:]]" "$CFG" \
       | grep -v -w recovery | head -1 \
       | sed -E "s|^[[:space:]]*linux[[:space:]]+/boot/vmlinuz-[^[:space:]]+[[:space:]]+||; s/[[:space:]]+/ /g; s/ $//" || true)
[[ -n "$ARGS" ]] || { echo "kexec-into: no GRUB linux line for $REL in $CFG" >&2; exit 1; }
CMD="BOOT_IMAGE=$IMG $ARGS"
if [[ "${X86_SEQ_DRY:-0}" == 1 ]]; then echo "[dry] kexec $REL cmdline: $CMD"; exit 0; fi
[[ -r "$IMG" && -r "$IRD" ]] || { echo "kexec-into: $IMG or $IRD missing" >&2; exit 1; }
kexec -l "$IMG" --initrd="$IRD" --command-line="$CMD"
echo "kexec-into: loaded $REL ($CMD); jumping"
systemctl kexec
