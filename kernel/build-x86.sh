#!/usr/bin/env bash
# Build one preemption-model variant of upstream linux-stable for the x86-64
# laptop (secondary testbed, generality check). Runs inside WSL Ubuntu on the
# laptop; installs on the laptop's bare-metal Ubuntu 24.04 as .deb packages.
# Usage: ./build-x86.sh rt|preempt|voluntary
#
# Source: linux-stable tag v6.12.105, the same release the rpi-6.12.y tree
# (73b1c78) merged for the Pi kernels. Base config: Ubuntu 24.04's own generic
# kernel config, so the laptop's hardware (NVMe, Wi-Fi, GPU) is supported.
# Each platform keeps its distro default CONFIG_HZ (Pi 250, Ubuntu x86 1000);
# results are never pooled across platforms, so this is stated, not equalised.
set -euo pipefail

MODEL="${1:?usage: build-x86.sh rt|preempt|voluntary}"
SRC="$HOME/rt-study/linux-x86"
BASE="$HOME/rt-study/x86-base/ubuntu-config-6.8.0-146-generic"
OUT="$HOME/rt-study/out-x86/$MODEL"

case "$MODEL" in
  rt)        LOCAL="-rt-v2"        ; WANT=CONFIG_PREEMPT_RT ;;
  preempt)   LOCAL="-preempt-v2"   ; WANT=CONFIG_PREEMPT ;;
  voluntary) LOCAL="-voluntary-v2" ; WANT=CONFIG_PREEMPT_VOLUNTARY ;;
  *) echo "unknown model: $MODEL" >&2; exit 1 ;;
esac

mkdir -p "$OUT"
cd "$SRC"

cp "$BASE" .config
# Ubuntu's config points at Canonical's cert files, which are not in this tree.
scripts/config --set-str SYSTEM_TRUSTED_KEYS ""
scripts/config --set-str SYSTEM_REVOCATION_KEYS ""
scripts/config --set-str LOCALVERSION "$LOCAL"
# Debug info + BTF makes the build several times larger and slower and is not
# needed for latency measurement. Identical across all three models.
scripts/config --disable DEBUG_INFO_DWARF5
scripts/config --disable DEBUG_INFO_BTF
scripts/config --enable  DEBUG_INFO_NONE

# Same preemption logic as build.sh: EXPERT for all three (PREEMPT_RT needs it),
# PREEMPT_DYNAMIC off so the model is fixed at compile time.
scripts/config --enable EXPERT
scripts/config --disable PREEMPT_DYNAMIC
scripts/config --disable PREEMPT_NONE
scripts/config --disable PREEMPT_VOLUNTARY
scripts/config --disable PREEMPT
scripts/config --disable PREEMPT_RT
scripts/config --enable  "${WANT#CONFIG_}"
make olddefconfig

if ! grep -q "^${WANT}=y" .config; then
  echo "FATAL: ${WANT} did not survive olddefconfig." >&2
  grep -E '^CONFIG_PREEMPT' .config >&2 || true
  exit 1
fi
if grep -q '^CONFIG_PREEMPT_DYNAMIC=y' .config; then
  echo "FATAL: PREEMPT_DYNAMIC is still on." >&2; exit 1
fi
echo "Preemption config as built:"
grep -E '^CONFIG_PREEMPT' .config

# bindeb-pkg writes the .debs to the parent directory of the source tree.
# Remove stale packages of this model first (match on the LOCALVERSION suffix).
rm -f ../linux-*"$LOCAL"_*.deb
make -j"$(nproc)" bindeb-pkg 2>&1 | tee "$OUT/build.log"

# Read the release only AFTER building: before the build, kernelrelease
# reports the previous model's stale include/config/kernel.release.
KREL=$(make -s kernelrelease)
[[ "$KREL" == *"$LOCAL" ]] || { echo "FATAL: built $KREL, expected suffix $LOCAL" >&2; exit 1; }
rm -f "$OUT"/*.deb
mv ../linux-*"$KREL"_*.deb "$OUT/"

# Provenance. If it is not recorded here, it did not happen.
cp .config "$OUT/config-$KREL"
git -C "$SRC" log -1 --format='%H' >"$OUT/source-commit"
gcc --version | head -1 >"$OUT/toolchain"
echo "$KREL" >"$OUT/kernelrelease"
sha256sum "$BASE" >"$OUT/base-config.sha256"
(cd "$OUT" && sha256sum ./*.deb) >"$OUT/debs.sha256"

echo "DONE: $KREL"
ls -la "$OUT"/*.deb
