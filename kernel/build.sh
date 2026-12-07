#!/usr/bin/env bash
# Build one preemption-model variant of the rpi-6.12.y kernel for the Pi 5.
# Runs inside WSL Ubuntu on the laptop. Usage: ./build.sh rt|preempt|voluntary
set -euo pipefail

MODEL="${1:?usage: build.sh rt|preempt|voluntary}"
SRC="$HOME/rt-study/linux"
OUT="$HOME/rt-study/out/$MODEL"
export ARCH=arm64 CROSS_COMPILE=aarch64-linux-gnu- KERNEL=kernel_2712

case "$MODEL" in
  rt)        LOCAL="-rt-v2"        ; WANT=CONFIG_PREEMPT_RT ;;
  preempt)   LOCAL="-preempt-v2"   ; WANT=CONFIG_PREEMPT ;;
  voluntary) LOCAL="-voluntary-v2" ; WANT=CONFIG_PREEMPT_VOLUNTARY ;;
  *) echo "unknown model: $MODEL" >&2; exit 1 ;;
esac

mkdir -p "$OUT"
cd "$SRC"

make bcm2712_defconfig
scripts/config --disable SYSTEM_TRUSTED_KEYS
scripts/config --disable SYSTEM_REVOCATION_KEYS
scripts/config --set-str LOCALVERSION "$LOCAL"

# PREEMPT_RT depends on EXPERT (kernel/Kconfig.preempt, verified on 6.12.105).
# Enabled for ALL three models so the configs differ only in preemption choice.
scripts/config --enable EXPERT

# Ubuntu ships Wi-Fi/BT firmware zstd-compressed (*.bin.zst). Without these,
# the vendor kernel cannot load brcmfmac43455 firmware and wlan0 never appears
# (verified 2026-09-21 on the RT boot). bcm2712_defconfig leaves them off.
scripts/config --enable FW_LOADER_COMPRESS
scripts/config --enable FW_LOADER_COMPRESS_ZSTD
scripts/config --enable FW_LOADER_COMPRESS_XZ

# The preemption model must be fixed at compile time. PREEMPT_DYNAMIC makes it
# a boot parameter, which would poison the three-kernel comparison.
scripts/config --disable PREEMPT_DYNAMIC
scripts/config --disable PREEMPT_NONE
scripts/config --disable PREEMPT_VOLUNTARY
scripts/config --disable PREEMPT
scripts/config --disable PREEMPT_RT
scripts/config --enable  "${WANT#CONFIG_}"
make olddefconfig

# olddefconfig resolves dependencies and can silently move a choice.
# Abort rather than build the wrong kernel.
if ! grep -q "^${WANT}=y" .config; then
  echo "FATAL: ${WANT} did not survive olddefconfig." >&2
  echo "Resulting preemption config:" >&2
  grep -E '^CONFIG_PREEMPT' .config >&2 || true
  echo "Check kernel/Kconfig.preempt in the source tree." >&2
  exit 1
fi
echo "Preemption config as built:"
grep -E '^CONFIG_PREEMPT' .config

make -j"$(nproc)" Image modules dtbs 2>&1 | tee "$OUT/build.log"

KREL=$(make -s kernelrelease)

# Stage a deployable tree: /boot/firmware payload plus modules.
rm -rf "$OUT/stage"
mkdir -p "$OUT/stage/boot/firmware/overlays"
make modules_install INSTALL_MOD_PATH="$OUT/stage" >>"$OUT/build.log" 2>&1
cp arch/arm64/boot/Image                     "$OUT/stage/boot/firmware/Image-$KREL"
cp arch/arm64/boot/dts/broadcom/bcm2712*.dtb "$OUT/stage/boot/firmware/"
cp arch/arm64/boot/dts/overlays/*.dtb*       "$OUT/stage/boot/firmware/overlays/"

# Provenance. If it is not recorded here, it did not happen.
cp .config "$OUT/config-$KREL"
git -C "$SRC" log -1 --format='%H' >"$OUT/source-commit"
${CROSS_COMPILE}gcc --version | head -1 >"$OUT/toolchain"
echo "$KREL" >"$OUT/kernelrelease"

tar -C "$OUT/stage" -czf "$OUT/kernel-$KREL.tar.gz" .
echo "DONE: $KREL"
echo "Artifact: $OUT/kernel-$KREL.tar.gz"
