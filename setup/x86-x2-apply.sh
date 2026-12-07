#!/usr/bin/env bash
# Deviation X2 (2026-11-29, user in chat: "Yes, prepare X2"; paper/x86-rule.md): nouveau is
# blacklisted on every study kernel. After a kexec the firmware does not reset the GA104 GPU, and
# nouveau oopsed in the kexec'd kernel (2026-11-28). Run once, before x86-restart.sh:
#   sudo mount /dev/disk/by-label/UBUNTU-SERV /mnt
#   sudo bash /mnt/rtx86/x86-x2-apply.sh
# Takes REQUIRED_CMDLINE from the params in the stick's repo.tar, puts it into the GRUB drop-in
# written by setup/x86-setup.sh (/etc/default/grub.d/99-rtstudy.cfg; a copy of the old file is
# kept in /var/lib/rtstudy-x86/), runs update-grub and checks every study kernel's GRUB line.
# Changes nothing else (no kernel, firmware or EFI change). Then: sudo reboot, and boot ubuntu again.
set -euo pipefail
STICK="$(cd "$(dirname "$0")" && pwd)"
[[ $EUID -eq 0 ]] || { echo "run with sudo"; exit 1; }
TS=$(date +%Y%m%dT%H%M%S)
LOGS="$STICK/logs"; mkdir -p "$LOGS"
exec > >(tee -a "$LOGS/x2-apply-$TS.log") 2>&1
stop() { echo "STOP: $*"; echo "Nothing was changed after this point. Photograph the screen."; sync; exit 1; }
echo "== X2: blacklist nouveau on every study kernel ($(date -Is), running $(uname -r))"

echo "== 1. parameters from the stick"
(cd "$STICK" && sha256sum -c repo.tar.sha256) || stop "repo.tar does not match its checksum"
P=$(mktemp); tar -xOf "$STICK/repo.tar" harness/x86/params-x86.env > "$P"
# shellcheck source=../harness/x86/params-x86.env
. "$P"; rm -f "$P"
echo "params: $PARAMS_STATUS"
echo "REQUIRED_CMDLINE: $REQUIRED_CMDLINE"
[[ "$PARAMS_STATUS" == FROZEN* ]] || stop "params are $PARAMS_STATUS, not FROZEN"
[[ "$REQUIRED_CMDLINE" == *nouveau* ]] || stop "this repo.tar is from before X2 (no nouveau in REQUIRED_CMDLINE)"

echo "== 2. GRUB drop-in"
F=/etc/default/grub.d/99-rtstudy.cfg
[[ -f "$F" ]] || stop "$F not found"
n=$(grep -c '^GRUB_CMDLINE_LINUX=' "$F" || true)
[[ "$n" == 1 ]] || stop "expected one GRUB_CMDLINE_LINUX line in $F, found $n"
mkdir -p /var/lib/rtstudy-x86
cp -p "$F" "/var/lib/rtstudy-x86/99-rtstudy.cfg.before-x2-$TS"
echo "--- before:"; cat "$F"
sed -i "s|^GRUB_CMDLINE_LINUX=.*|GRUB_CMDLINE_LINUX=\"\${GRUB_CMDLINE_LINUX} $REQUIRED_CMDLINE\"|" "$F"
echo "--- after:"; cat "$F"
grep -qxF "GRUB_CMDLINE_LINUX=\"\${GRUB_CMDLINE_LINUX} $REQUIRED_CMDLINE\"" "$F" || stop "the new line is not in $F"

echo "== 3. update-grub"
update-grub

echo "== 4. check every study kernel's GRUB line"
for m in $KERNELS; do
  rel="${KERNEL_VERSION}-$m${KERNEL_RELEASE_SUFFIX}"
  c=$(grep -E "^[[:space:]]*linux[[:space:]]+/boot/vmlinuz-$rel " /boot/grub/grub.cfg \
      | grep -v -w recovery | grep -c -- "$REQUIRED_CMDLINE" || true)
  (( c >= 1 )) || stop "the GRUB line for $rel lacks '$REQUIRED_CMDLINE'"
  echo "ok: $rel GRUB line has '$REQUIRED_CMDLINE'"
done
if [[ -x /opt/rtstudy/harness-x86/kexec-into.sh ]]; then   # what a kexec into PREEMPT would boot with
  X86_SEQ_DRY=1 /opt/rtstudy/harness-x86/kexec-into.sh "${KERNEL_VERSION}-preempt${KERNEL_RELEASE_SUFFIX}" || true
fi
grep -E "^menuentry 'Windows" /boot/grub/grub.cfg | head -1 || echo "NOTE: no Windows entry in the GRUB menu (the firmware menu still has it)"
sync
echo
echo "== X2 APPLIED ($(date -Is))"
echo "Now type:  sudo reboot"
echo "At the ASUS logo tap ESC, choose ubuntu, log in, and run the two start commands."
