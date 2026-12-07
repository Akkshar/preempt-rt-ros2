#!/usr/bin/env bash
# Final x86 session, from the USB stick, logged in on the laptop's Ubuntu (any kernel), with the
# charger in and internet (hotspot):
#   sudo mount /dev/disk/by-label/UBUNTU-SERV /mnt && sudo bash /mnt/rtx86/x86-final.sh
# Part A (now, interactive, ~3 min): checks the firmware boot order, installs the FROZEN harness
# from the stick, fixes the dual-boot clock (local RTC, Asia/Kolkata), notes the room state, arms
# the check for the next boot, and reboots into the PREEMPT kernel with a GRUB one-shot.
# Part B (next boot, unattended; /opt/rtstudy/x86-check.sh): verifies that GRUB booted the kernel it
# was told to (the sequencer depends on it), runs one 60 s-phase check run with the frozen
# parameters (turbo off), and only if everything passes starts the 10 rounds via x86-start-seq.sh.
# Every result is written to the stick (rtx86/logs/final-*). Nothing is measured while you watch.
set -euo pipefail
STICK="$(cd "$(dirname "$0")" && pwd)"
LOGS="$STICK/logs"; mkdir -p "$LOGS"
LOG="$LOGS/final-$(date +%Y%m%dT%H%M%S).log"
exec > >(tee -a "$LOG") 2>&1
[[ $EUID -eq 0 ]] || { echo "run with sudo"; exit 1; }
step() { echo; echo "== $* ($(date -Is))"; sync; }

step "1. firmware boot order must start with the active ubuntu entry"
order=$(efibootmgr | sed -n 's/^BootOrder: //p'); first=${order%%,*}
label=$(efibootmgr | sed -n "s/^Boot${first}\* \(.*\)/\1/p" | awk '{print $1}')
efibootmgr | grep -E '^Boot(Order|Current)'
if [[ "$label" != ubuntu ]]; then
  echo "STOP: BootOrder starts with '${label:-?}'. In Windows run setup\\x86-bootorder.ps1 as administrator"
  echo "(or BIOS: F2 -> Boot -> Boot Option #1 = ubuntu), then run this script again."
  exit 1
fi

step "2. frozen harness from the stick"
(cd "$STICK" && sha256sum -c repo.tar.sha256)
REPO=/opt/rtstudy/repo
rm -rf "$REPO"; mkdir -p "$REPO"; tar -xf "$STICK/repo.tar" -C "$REPO"; cp "$STICK/repo.commit" "$REPO/COMMIT"
# shellcheck source=../harness/x86/params-x86.env
. "$REPO/harness/x86/params-x86.env"
[[ "$PARAMS_STATUS" == FROZEN* ]] || { echo "STOP: params are $PARAMS_STATUS, not FROZEN"; exit 1; }
install -m 755 "$REPO"/harness/x86/*.sh /opt/rtstudy/harness-x86/
install -m 644 "$REPO"/harness/x86/params-x86.env /opt/rtstudy/harness-x86/
install -m 644 "$REPO"/harness/x86/rtx86-seq.service /etc/systemd/system/
systemctl daemon-reload
echo "commit $(cat "$REPO/COMMIT")"; sha256sum /opt/rtstudy/harness-x86/*
grep -E '^(PARAMS_STATUS|NO_TURBO|ABORT_TEMP_C|START_TEMP_MAX_C|PHASE_DURATION_S|ROUNDS|REQUIRED_CMDLINE)=' /opt/rtstudy/harness-x86/params-x86.env

step "3. clock: both systems keep the hardware clock in local time (Asia/Kolkata)"
rfkill unblock all 2>/dev/null || true
timedatectl set-ntp true || true
for _ in $(seq 1 30); do [[ "$(timedatectl show -p NTPSynchronized --value)" == yes ]] && break; sleep 2; done
echo "NTP synchronized: $(timedatectl show -p NTPSynchronized --value)"
timedatectl set-timezone Asia/Kolkata
timedatectl set-local-rtc 1 --adjust-system-clock
timedatectl | sed 's/^/  /'

step "4. room state (recorded with the sequence)"
read -r -p "Ceiling fan on/off? " FAN </dev/tty
read -r -p "AC on/off (and set temperature if on)? " AC </dev/tty
read -r -p "Window open/closed? " WIN </dev/tty
mkdir -p /var/lib/rtstudy-x86/seq
printf 'noted=%s\nfan=%s\nac=%s\nwindow=%s\n' "$(date -Is)" "$FAN" "$AC" "$WIN" | tee /var/lib/rtstudy-x86/seq/room-start.env

step "5. arm the check for the next boot and reboot into PREEMPT with a GRUB one-shot"
install -m 755 "$REPO/setup/x86-check.sh" /opt/rtstudy/x86-check.sh
cat > /etc/systemd/system/rtx86-check.service <<'EOF'
[Unit]
Description=x86 final check (GRUB one-shot, 60 s check run, then start the rounds)
After=multi-user.target
ConditionPathExists=/var/lib/rtstudy-x86/check/PENDING

[Service]
Type=oneshot
ExecStart=/opt/rtstudy/x86-check.sh
TimeoutStartSec=infinity

[Install]
WantedBy=multi-user.target
EOF
mkdir -p /var/lib/rtstudy-x86/check; rm -f /var/lib/rtstudy-x86/check/*
echo "${KERNEL_VERSION}-preempt${KERNEL_RELEASE_SUFFIX}" > /var/lib/rtstudy-x86/check/EXPECT
touch /var/lib/rtstudy-x86/check/PENDING
systemctl daemon-reload; systemctl enable rtx86-check.service
SUB=$(grep -o "gnulinux-advanced-[0-9a-f-]*" /boot/grub/grub.cfg | head -1 || true)
ENT=$(grep -o "gnulinux-${KERNEL_VERSION}-preempt${KERNEL_RELEASE_SUFFIX}-advanced-[0-9a-f-]*" /boot/grub/grub.cfg | head -1 || true)
[[ -n "$SUB" && -n "$ENT" ]] || { echo "STOP: no GRUB entry for the PREEMPT kernel"; exit 1; }
grub-reboot "$SUB>$ENT"; grub-editenv list
step "PART A DONE"
echo "The laptop now reboots. DO NOT TOUCH THE KEYBOARD (not even in the GRUB menu) and do not log in."
echo "It checks itself (~10 min), then starts the 10 rounds (~13 h) or, if a check fails, stops"
echo "and waits. Leave the charger in and the room as it is. Results and logs go to this stick."
sync
read -r -p "Press Enter to reboot. " _ </dev/tty
systemctl reboot
