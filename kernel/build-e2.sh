#!/usr/bin/env bash
# E2 (paper/journal-extension-plan.md, option E2b): build the Raspberry Pi vendor tree rpi-6.6.y
# with the pre-merge out-of-tree PREEMPT_RT patch from kernel.org, for the Pi 5, with the same
# options as kernel/build.sh (rt). Runs inside WSL Ubuntu on the laptop.
#   ./build-e2.sh <rpi-6.6.y git repo (bare is fine)> <patch-6.6.78-rt51.patch.xz>
#
# Gate 1 (paper/experiment-sequence.md): the patch must apply to the vendor tree without rejects
# (a dry run first; offsets and fuzz are logged, not fatal), and CONFIG_PREEMPT_RT=y must survive
# olddefconfig. The script stops before building if either fails.
set -euo pipefail

REPO="${1:?usage: build-e2.sh <rpi-6.6.y repo> <patch.xz>}"
PATCH="${2:?usage: build-e2.sh <rpi-6.6.y repo> <patch.xz>}"
SRC="$HOME/rt-study/linux-6.6"
OUT="$HOME/rt-study/out/e2"
REF_CONFIG="$(dirname "$(readlink -f "$0")")/rt/v2/config-6.12.105-rt-v2+"
export ARCH=arm64 CROSS_COMPILE=aarch64-linux-gnu- KERNEL=kernel_2712
LOCAL="-e2"
WANT=CONFIG_PREEMPT_RT

mkdir -p "$OUT"
[[ -d "$SRC/.git" ]] || git clone --branch rpi-6.6.y "$REPO" "$SRC"
cd "$SRC"
git log -1 --format='%H' >"$OUT/source-commit"
echo "vendor tree: $(cat "$OUT/source-commit") ($(make -s kernelversion))"
sha256sum "$PATCH" | awk '{print $1}' >"$OUT/rt-patch.sha256"
basename "$PATCH" >"$OUT/rt-patch"

if [[ -f localversion-rt ]]; then
  echo "RT patch already applied ($(cat localversion-rt))"
else
  if ! xzcat "$PATCH" | patch -p1 --dry-run --forward --batch >"$OUT/patch-dryrun.log" 2>&1; then
    echo "GATE 1 FAIL: the RT patch does not apply cleanly; rejects:" >&2
    grep -iE 'FAILED|rej|malformed' "$OUT/patch-dryrun.log" >&2 || tail -20 "$OUT/patch-dryrun.log" >&2
    exit 2
  fi
  xzcat "$PATCH" | patch -p1 --forward --batch >"$OUT/patch.log" 2>&1
  echo "patch applied; offsets/fuzz:"
  grep -cE 'offset|fuzz' "$OUT/patch.log" || true
  grep -E 'fuzz' "$OUT/patch.log" || true
fi

make bcm2712_defconfig
scripts/config --disable SYSTEM_TRUSTED_KEYS
scripts/config --disable SYSTEM_REVOCATION_KEYS
scripts/config --set-str LOCALVERSION "$LOCAL"
scripts/config --enable EXPERT
scripts/config --enable FW_LOADER_COMPRESS
scripts/config --enable FW_LOADER_COMPRESS_ZSTD
scripts/config --enable FW_LOADER_COMPRESS_XZ
scripts/config --disable PREEMPT_DYNAMIC
scripts/config --disable PREEMPT_NONE
scripts/config --disable PREEMPT_VOLUNTARY
scripts/config --disable PREEMPT
scripts/config --disable PREEMPT_RT
scripts/config --enable  "${WANT#CONFIG_}"
make olddefconfig

if ! grep -q "^${WANT}=y" .config; then
  echo "GATE 1 FAIL: ${WANT} did not survive olddefconfig:" >&2
  grep -E '^CONFIG_PREEMPT|ARCH_SUPPORTS_RT' .config >&2 || true
  exit 3
fi
echo "GATE 1 PASS: patch applied, ${WANT}=y"

# Timing-relevant options against the 6.12 RT study kernel (descriptive; differences go into the
# E2 rule's confound list, they do not stop the build).
KEYS='^CONFIG_(HZ|HZ_[0-9]+|NO_HZ[A-Z_]*|HIGH_RES_TIMERS|PREEMPT[A-Z_]*|RCU_BOOST[A-Z_]*|IRQ_FORCED_THREADING|CPU_FREQ_DEFAULT_GOV_[A-Z]+|CPU_IDLE|ARM_PSCI_CPUIDLE|SCHED_[A-Z_]*|NUMA)='
diff <(grep -E "$KEYS" "$REF_CONFIG" | sort) <(grep -E "$KEYS" .config | sort) >"$OUT/config-diff-vs-6.12-rt.txt" || true
echo "timing-relevant config differences vs 6.12 RT (< 6.12, > 6.6):"
cat "$OUT/config-diff-vs-6.12-rt.txt"

make -j"$(nproc)" Image modules dtbs 2>&1 | tee "$OUT/build.log"
KREL=$(make -s kernelrelease)

rm -rf "$OUT/stage"
mkdir -p "$OUT/stage/boot/firmware/overlays"
make modules_install INSTALL_MOD_PATH="$OUT/stage" >>"$OUT/build.log" 2>&1
cp arch/arm64/boot/Image                     "$OUT/stage/boot/firmware/Image-$KREL"
cp arch/arm64/boot/dts/broadcom/bcm2712*.dtb "$OUT/stage/boot/firmware/"
cp arch/arm64/boot/dts/overlays/*.dtb*       "$OUT/stage/boot/firmware/overlays/"
cp arch/arm64/boot/dts/overlays/README       "$OUT/stage/boot/firmware/overlays/" 2>/dev/null || true

cp .config "$OUT/config-$KREL"
${CROSS_COMPILE}gcc --version | head -1 >"$OUT/toolchain"
echo "$KREL" >"$OUT/kernelrelease"

tar -C "$OUT/stage" -czf "$OUT/kernel-$KREL.tar.gz" .
(cd "$OUT" && sha256sum "kernel-$KREL.tar.gz" >tarball.sha256)
echo "DONE: $KREL"
echo "Artifact: $OUT/kernel-$KREL.tar.gz"
