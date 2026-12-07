#!/usr/bin/env bash
# One-shot bootstrap of the laptop's Ubuntu 24.04 Server for the x86 replication, run from the
# installer USB stick (label UBUNTU-SERV) after the 2026-11-21 install, whose installer stopped at
# the boot-entry step (the ASUS firmware refuses to rewrite Boot0001; the existing "ubuntu" entry
# already works). It finishes what the installer did not, then runs setup/x86-setup.sh and arms
# a one-time dry run on the RT kernel for the next boot.
#
#   sudo mount /dev/disk/by-label/UBUNTU-SERV /mnt && sudo bash /mnt/rtx86/x86-bootstrap.sh
#
# Layout on the stick: /mnt/rtx86/{x86-bootstrap.sh, x86-dryrun.sh, repo.tar, repo.commit,
# out-x86/{rt,preempt,voluntary}/}, logs go to /mnt/rtx86/logs/. The ISO's own package pool on the
# stick is used only to get wpasupplicant (Wi-Fi) before there is internet.
# Never touches Windows, the EFI boot entries, or any partition. Safe to run twice.
set -euo pipefail
STICK="$(cd "$(dirname "$0")" && pwd)"        # .../rtx86
ISO="$(dirname "$STICK")"                    # stick root (ISO files: dists/, pool/)
LOGS="$STICK/logs"; mkdir -p "$LOGS"
LOG="$LOGS/bootstrap-$(date +%Y%m%dT%H%M%S).log"
exec > >(tee -a "$LOG") 2>&1
step() { echo; echo "== $* ($(date -Is))"; sync; }
[[ $EUID -eq 0 ]] || { echo "run with sudo"; exit 1; }

step "0. state before"
uname -r; hostname; ip -br addr || true; lsblk -o NAME,SIZE,FSTYPE,LABEL,MOUNTPOINTS || true

step "1. host name rtx86"
echo rtx86 > /etc/hostname
hostname rtx86
sed -i '/^127\.0\.1\.1/d' /etc/hosts
echo "127.0.1.1 rtx86" >> /etc/hosts
cat /etc/hostname; grep 127.0.1.1 /etc/hosts

step "2. apt sources (the installer never restored them)"
# No background apt during setup (a boot-time catch-up run would hold the dpkg lock), and let
# every apt/dpkg call wait for a lock instead of failing.
systemctl stop apt-daily.timer apt-daily-upgrade.timer apt-daily.service apt-daily-upgrade.service \
  unattended-upgrades.service 2>/dev/null || true
echo 'DPkg::Lock::Timeout "600";' > /etc/apt/apt.conf.d/99rtx86-lock-timeout
S=/etc/apt/sources.list.d
if [[ ! -e $S/ubuntu.sources && -e $S/ubuntu.sources.curtin.orig ]]; then
  cp $S/ubuntu.sources.curtin.orig $S/ubuntu.sources
fi
# The installer leaves a "file:///cdrom" source behind (it removes it only in the steps that never
# ran); with no disc mounted there, every apt-get update fails. Switch it off wherever it is.
for f in /etc/apt/sources.list /etc/apt/sources.list.d/*.list; do
  [[ -f "$f" ]] && sed -i -E 's|^([[:space:]]*[^#[:space:]].*file:/+cdrom.*)$|# disabled by rtx86 bootstrap: \1|' "$f"
done
for f in /etc/apt/sources.list.d/*.sources; do
  [[ -f "$f" ]] && grep -qE 'file:/+cdrom' "$f" && mv "$f" "$f.disabled-rtx86"
done
ls -la $S; cat $S/ubuntu.sources 2>/dev/null || echo "no ubuntu.sources"
echo "--- active apt source lines:"; grep -rnE '^[[:space:]]*(deb|URIs:)' /etc/apt/sources.list $S 2>/dev/null || true
TMPSRC=$S/zz-rtx86-stick.sources
if [[ -d "$ISO/dists/noble" ]]; then
  printf 'Types: deb\nURIs: file:%s\nSuites: noble\nComponents: main restricted\nTrusted: yes\n' "$ISO" > "$TMPSRC"
fi
apt-get update -q || true

step "3. Wi-Fi support"
if ! command -v wpa_supplicant >/dev/null; then
  DEBIAN_FRONTEND=noninteractive apt-get install -y -q wpasupplicant || true
fi
command -v wpa_supplicant || echo "WARNING: wpasupplicant not installed"

step "4. internet"
rfkill unblock all 2>/dev/null || true   # an interrupted dry run can leave the radios soft-blocked
online() { getent hosts archive.ubuntu.com >/dev/null 2>&1; }   # DNS answers -> routed network
if ! online; then
  WIFI=""
  for n in /sys/class/net/wl*; do [[ -e "$n" ]] && { WIFI=${n##*/}; break; }; done
  echo "Wi-Fi interface: ${WIFI:-none}"
  if [[ -n "$WIFI" ]]; then
    read -r -p "Wi-Fi network name (SSID): " SSID </dev/tty
    read -r -s -p "Wi-Fi password (not shown): " PSK </dev/tty; echo
    esc() { printf '%s' "$1" | sed 's/\\/\\\\/g; s/"/\\"/g'; }
    umask 077
    cat > /etc/netplan/60-rtx86-wifi.yaml <<EOF
network:
  version: 2
  wifis:
    $WIFI:
      dhcp4: true
      optional: true
      access-points:
        "$(esc "$SSID")":
          password: "$(esc "$PSK")"
EOF
    unset PSK
    chmod 600 /etc/netplan/60-rtx86-wifi.yaml
    netplan apply || true
    for _ in $(seq 1 30); do online && break; sleep 2; done
  fi
fi
if ! online; then
  echo "NO INTERNET. Check the hotspot / Wi-Fi name and password and run this script again."
  echo "(To re-enter them: sudo rm /etc/netplan/60-rtx86-wifi.yaml, then run the script again.)"
  exit 2
fi
echo "internet OK"; ip -br addr

step "5. SSH server and os-prober (Windows entry in the GRUB menu)"
DEBIAN_FRONTEND=noninteractive dpkg --configure -a || true   # repairs an interrupted earlier run
apt-get update -q
DEBIAN_FRONTEND=noninteractive apt-get install -y -q openssh-server os-prober curl
rm -f "$TMPSRC"; apt-get update -q || true
# (GRUB settings, incl. the Windows entry and the kernel-parity boot options: setup/x86-setup.sh)

step "6. repo snapshot and kernels from the stick"
REPO=/opt/rtstudy/repo
rm -rf "$REPO"; mkdir -p "$REPO"
(cd "$STICK" && sha256sum -c repo.tar.sha256)
tar -xf "$STICK/repo.tar" -C "$REPO"
cp "$STICK/repo.commit" "$REPO/COMMIT"; cat "$REPO/COMMIT"
DEBS=/opt/rtstudy/out-x86
rm -rf "$DEBS"; cp -r "$STICK/out-x86" "$DEBS"

step "7. study setup (setup/x86-setup.sh)"
# ROS 2 apt-source package from the stick (avoids GitHub's 60/h API limit on a shared hotspot IP).
for f in "$STICK"/ros2-apt-source_*.deb; do
  [[ -f "$f" ]] && (cd "$STICK" && sha256sum -c ros2-apt-source.sha256) && export ROS_APT_SOURCE_DEB="$f"
done
bash "$REPO/setup/x86-setup.sh" /opt/rtstudy/x86-setup "$REPO" "$DEBS"
cp /opt/rtstudy/x86-setup/versions.txt "$LOGS/versions.txt"
echo "--- GRUB menu entries:"; grep -E "^menuentry|^submenu|menuentry '" /boot/grub/grub.cfg | sed 's/{.*//' | head -40

step "8. arm the one-time dry run (RT kernel, 60 s phases) for the next boot"
SUB=$(grep -o "gnulinux-advanced-[0-9a-f-]*" /boot/grub/grub.cfg | head -1 || true)
ENT=$(grep -o "gnulinux-6.12.105-rt-v2-advanced-[0-9a-f-]*" /boot/grub/grub.cfg | head -1 || true)
[[ -n "$SUB" && -n "$ENT" ]] || { echo "no GRUB entry for the RT kernel: dry run NOT armed"; exit 3; }
D=/opt/rtstudy/harness-x86-dryrun
rm -rf "$D"; cp -r /opt/rtstudy/harness-x86 "$D"
# Dry-run copy only: 60 s phases; a start gate loose enough that both phases run (the cooldown log
# in run.log gives the idle temperatures for freezing START_TEMP_MAX_C); abort at 99 C instead of
# 95 C (user decision 2026-11-21, dry run only: measure the real peak; the CPU's own limit is
# 100 C) -- the study's params-x86.env keeps 95 C until the user sets it from this data.
sed -i 's/^PHASE_DURATION_S=.*/PHASE_DURATION_S=60/; s/^START_TEMP_MAX_C=.*/START_TEMP_MAX_C=80/; s/^ABORT_TEMP_C=.*/ABORT_TEMP_C=99/' "$D/params-x86.env"
grep -E '^(PHASE_DURATION_S|START_TEMP_MAX_C|ABORT_TEMP_C)=' "$D/params-x86.env"
install -m 755 "$STICK/x86-dryrun.sh" /opt/rtstudy/x86-dryrun.sh
cat > /etc/systemd/system/rtx86-dryrun.service <<'EOF'
[Unit]
Description=x86 one-time dry run (60 s phases), results to the USB stick
After=multi-user.target
ConditionPathExists=/var/lib/rtstudy-x86/dryrun/PENDING

[Service]
Type=oneshot
ExecStart=/opt/rtstudy/x86-dryrun.sh
TimeoutStartSec=infinity

[Install]
WantedBy=multi-user.target
EOF
mkdir -p /var/lib/rtstudy-x86/dryrun; touch /var/lib/rtstudy-x86/dryrun/PENDING
systemctl daemon-reload; systemctl enable rtx86-dryrun.service
grub-reboot "$SUB>$ENT"; grub-editenv list

step "BOOTSTRAP DONE"
echo "Next boot: RT kernel, the dry run runs by itself (about 10-35 min), writes to the stick, then"
echo "the laptop restarts into Windows (via the Windows entry in the GRUB menu)."
echo "Leave the stick in and the charger connected."
efibootmgr 2>/dev/null | grep -E '^Boot(Order|Current)' || true
sync
read -r -p "Press Enter to reboot now. If Windows is first in the firmware boot order, tap ESC at the ASUS logo and choose 'ubuntu' once. " _ </dev/tty
systemctl reboot
