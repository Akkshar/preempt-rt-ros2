#!/usr/bin/env bash
# Switch the Pi to one of the study kernels and reboot. Runs on the Pi as
# root; needs approval per use (CLAUDE.md hard rule 5).
#   sudo /opt/rtstudy/harness/switch-kernel.sh rt|preempt|voluntary|e2
#
# Rewrites only the kernel= line (and, for e2, an os_prefix= line) in /boot/firmware/config.txt,
# from a fixed whitelist, after a timestamped backup. After reboot, the laptop confirms with
# `uname -r` (campaign.py refuses to run a block on the wrong kernel).
#
# e2 (paper/e2-patch-rule.md, added 2026-11-26): the K66 kernel lives under /boot/firmware/e2/
# (kernel/install-e2.sh) and is selected with os_prefix=e2/. For the three 6.12 kernels any
# os_prefix= line is removed, so their boot is exactly as before the E2 change.
set -euo pipefail

MODEL="${1:?usage: switch-kernel.sh rt|preempt|voluntary|e2}"
GEN=v2
PREFIX=""
case "$MODEL" in
  rt|preempt|voluntary) KREL="6.12.105-$MODEL-$GEN+" ;;
  e2) KREL="6.6.78-rt51-e2+"; PREFIX="e2/" ;;
  *) echo "unknown model: $MODEL" >&2; exit 1 ;;
esac

CFG=/boot/firmware/config.txt
IMG="Image-$KREL"
[[ -f "/boot/firmware/$PREFIX$IMG" ]] || { echo "missing /boot/firmware/$PREFIX$IMG (not deployed)" >&2; exit 1; }
[[ -d "/lib/modules/$KREL" ]]  || { echo "missing /lib/modules/$KREL (not deployed)" >&2; exit 1; }
if [[ -n "$PREFIX" ]]; then
  for f in cmdline.txt bcm2712-rpi-5-b.dtb overlays; do
    [[ -e "/boot/firmware/$PREFIX$f" ]] || { echo "missing /boot/firmware/$PREFIX$f (not deployed)" >&2; exit 1; }
  done
fi
n=$(grep -c '^kernel=' "$CFG" || true)
[[ "$n" == 1 ]] || { echo "expected exactly one kernel= line in $CFG, found $n" >&2; exit 1; }
p=$(grep -c '^os_prefix=' "$CFG" || true)
[[ "$p" -le 1 ]] || { echo "expected at most one os_prefix= line in $CFG, found $p" >&2; exit 1; }

cp -p "$CFG" "$CFG.bak-$(date +%Y%m%dT%H%M%S)"
sed -i '/^os_prefix=/d' "$CFG"
if [[ -n "$PREFIX" ]]; then
  sed -i "s|^kernel=.*|os_prefix=$PREFIX\nkernel=$IMG|" "$CFG"
else
  sed -i "s|^kernel=.*|kernel=$IMG|" "$CFG"
fi
grep -n -E '^(os_prefix|kernel)=' "$CFG"
sync
echo "switching to $KREL; rebooting"
systemctl reboot
