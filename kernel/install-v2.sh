#!/usr/bin/env bash
# Install the three v2 study kernels side by side on the Pi (NVMe testbed).
# Runs on the Pi as root:  sudo bash install-v2.sh <dir-with-tarballs-and-sha256>
#
# Does NOT change which kernel boots: harness/switch-kernel.sh owns the
# config.txt kernel= line. Follows ~/install-rt.sh (v1): Image + modules per
# kernel; dtb + overlays from the same source commit (73b1c78) as v1.
set -euo pipefail

SRC="${1:?usage: install-v2.sh <dir with kernel-*-v2+.tar.gz and *.sha256>}"
FW=/boot/firmware
STAGE=$(mktemp -d)
trap 'rm -rf "$STAGE"' EXIT

echo "== verify tarball checksums against the repo's kernel/<model>/v2/tarball.sha256 =="
for m in rt preempt voluntary; do
  (cd "$SRC" && sha256sum -c "$m.sha256")
done

echo "== one-time backups (never overwritten) =="
cp -n "$FW/config.txt"  "$FW/config.txt.stock.bak"
cp -n "$FW/cmdline.txt" "$FW/cmdline.txt.stock.bak"
cp -n "$FW/bcm2712-rpi-5-b.dtb" "$FW/bcm2712-rpi-5-b.dtb.v1" 2>/dev/null || true

for m in rt preempt voluntary; do
  KREL="6.12.105-$m-v2+"
  echo "== install $KREL =="
  mkdir -p "$STAGE/$m"
  tar -C "$STAGE/$m" -xzf "$SRC/kernel-$KREL.tar.gz"
  cp "$STAGE/$m/boot/firmware/Image-$KREL" "$FW/Image-$KREL"
  rm -rf "/lib/modules/$KREL"
  cp -a "$STAGE/$m/lib/modules/$KREL" /lib/modules/
  depmod "$KREL"
done

echo "== dtb + overlays (same source commit for all three; identical to v1) =="
cmp -s "$STAGE/rt/boot/firmware/bcm2712-rpi-5-b.dtb" "$FW/bcm2712-rpi-5-b.dtb" \
  && echo "bcm2712-rpi-5-b.dtb unchanged from v1" \
  || { echo "bcm2712-rpi-5-b.dtb differs from installed copy; updating"; \
       cp "$STAGE/rt/boot/firmware/bcm2712-rpi-5-b.dtb" "$FW/bcm2712-rpi-5-b.dtb"; }
cp -r "$STAGE/rt/boot/firmware/overlays/." "$FW/overlays/"
sync

echo "== installed =="
ls -la "$FW"/Image-6.12.105-*
ls -d /lib/modules/6.12.105-*
echo "current boot line (unchanged): $(grep -n '^kernel=' "$FW/config.txt")"
