#!/usr/bin/env bash
# E2 (paper/e2-patch-rule.md): install the K66 kernel (rpi-6.6.y + patch-6.6.78-rt51) beside the
# three 6.12 study kernels, without changing which kernel boots. Runs on the Pi as root (ask first):
#   sudo bash install-e2.sh <dir with kernel-<KREL>.tar.gz and tarball.sha256>
#
# Layout: everything the firmware loads for K66 goes under /boot/firmware/e2/ and is selected with
# os_prefix=e2/ (kernel, device tree, overlays and cmdline.txt are all read through the prefix), so
# the 6.12 kernels' files in /boot/firmware/ are never touched. Modules go to /lib/modules/<KREL>.
# First boot: tryboot only (one boot; the next reboot returns to config.txt). Permanent switching is
# harness/switch-kernel.sh e2, used by chain.py between E2 sub-blocks.
set -euo pipefail

SRC="${1:?usage: install-e2.sh <dir with kernel tarball and tarball.sha256>}"
FW=/boot/firmware
DST="$FW/e2"
STAGE=$(mktemp -d)
trap 'rm -rf "$STAGE"' EXIT

echo "== verify tarball checksum =="
(cd "$SRC" && sha256sum -c tarball.sha256)
TAR=$(cd "$SRC" && awk '{print $2}' tarball.sha256 | tr -d '*')
KREL=${TAR#kernel-}; KREL=${KREL%.tar.gz}
echo "KREL=$KREL"
[[ "$KREL" == 6.6.78-rt* ]] || { echo "unexpected release $KREL" >&2; exit 1; }

tar -C "$STAGE" -xzf "$SRC/$TAR"
[[ -f "$STAGE/boot/firmware/Image-$KREL" && -d "$STAGE/lib/modules/$KREL" ]] || { echo "tarball layout wrong" >&2; exit 1; }

echo "== install into $DST (6.12 files untouched) =="
mkdir -p "$DST/overlays"
cp "$STAGE/boot/firmware/Image-$KREL" "$DST/"
cp "$STAGE"/boot/firmware/bcm2712*.dtb "$DST/"
cp -r "$STAGE"/boot/firmware/overlays/. "$DST/overlays/"
cp -p "$FW/cmdline.txt" "$DST/cmdline.txt"
cmp "$FW/cmdline.txt" "$DST/cmdline.txt" && echo "cmdline.txt copied unchanged: $(cat "$DST/cmdline.txt")"

echo "== modules =="
rm -rf "/lib/modules/$KREL"
cp -a "$STAGE/lib/modules/$KREL" /lib/modules/
depmod "$KREL"

echo "== tryboot.txt for the first boot (config.txt itself is not changed) =="
CFG="$FW/config.txt"
n=$(grep -c '^kernel=' "$CFG" || true)
[[ "$n" == 1 ]] || { echo "expected exactly one kernel= line in $CFG, found $n" >&2; exit 1; }
[[ ! -e "$FW/tryboot.txt" ]] || cp -p "$FW/tryboot.txt" "$FW/tryboot.txt.bak-$(date +%Y%m%dT%H%M%S)"
sed -e '/^os_prefix=/d' -e "s|^kernel=.*|os_prefix=e2/\nkernel=Image-$KREL|" "$CFG" >"$FW/tryboot.txt"
diff "$CFG" "$FW/tryboot.txt" || true
sync
echo "INSTALLED $KREL. First boot (ask first): sudo reboot '0 tryboot'   (systemd 255: 'systemctl reboot ARG' is refused)"
