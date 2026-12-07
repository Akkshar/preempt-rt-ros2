#!/usr/bin/env bash
# One-time software setup of the laptop's Ubuntu 24.04 install for the x86 replication
# (paper/x86-replication-plan.md). Runs on the laptop as root, with mains and internet connected:
#   sudo bash x86-setup.sh <out-dir> <repo-dir> <x86-debs-dir>
# <repo-dir>: a checkout of this repository (e.g. cloned from the backup bundle on the USB stick).
# <x86-debs-dir>: the out-x86 tree (rt/, preempt/, voluntary/ with the .debs and debs.sha256).
#
# Installs only what the study needs; no `apt upgrade`, never `autoremove`. Holds Ubuntu's generic
# kernel packages so an update cannot add a kernel or change the GRUB default mid-study. Writes the
# exact versions of everything relevant to <out-dir>/versions.txt.
set -euo pipefail
OUT="${1:?usage: x86-setup.sh <out-dir> <repo-dir> <x86-debs-dir>}"
REPO="${2:?usage: x86-setup.sh <out-dir> <repo-dir> <x86-debs-dir>}"
DEBS="${3:?usage: x86-setup.sh <out-dir> <repo-dir> <x86-debs-dir>}"
mkdir -p "$OUT"
export DEBIAN_FRONTEND=noninteractive

echo "== disable automatic updates (no background package activity, no surprise kernels) =="
systemctl disable --now unattended-upgrades.service apt-daily.timer apt-daily-upgrade.timer 2>/dev/null || true
systemctl stop apt-daily.service apt-daily-upgrade.service 2>/dev/null || true
while fuser /var/lib/dpkg/lock-frontend /var/lib/dpkg/lock >/dev/null 2>&1; do sleep 5; done
held=()
for p in linux-generic linux-image-generic linux-headers-generic linux-generic-hwe-24.04 \
         linux-image-generic-hwe-24.04 linux-headers-generic-hwe-24.04; do
  dpkg-query -W "$p" >/dev/null 2>&1 && held+=("$p")
done
(( ${#held[@]} )) && apt-mark hold "${held[@]}"

echo "== laptop must not sleep during unattended runs (lid, idle) =="
mkdir -p /etc/systemd/logind.conf.d
cat > /etc/systemd/logind.conf.d/rtstudy-no-sleep.conf <<'EOF'
[Login]
HandleLidSwitch=ignore
HandleLidSwitchExternalPower=ignore
HandleLidSwitchDocked=ignore
IdleAction=ignore
EOF
systemctl mask sleep.target suspend.target hibernate.target hybrid-sleep.target

echo "== study kernels (checksums first) =="
for m in rt preempt voluntary; do
  (cd "$DEBS/$m" && sha256sum -c debs.sha256)
done
dpkg -i "$DEBS"/{rt,preempt,voluntary}/linux-image-*.deb "$DEBS"/{rt,preempt,voluntary}/linux-headers-*.deb

echo "== GRUB: saved default, visible menu, Windows entry, kernel parity =="
# All settings in one drop-in that is read after /etc/default/grub and after the installer's own
# /etc/default/grub.d/50-curtin-settings.cfg (which can set GRUB_DISABLE_OS_PROBER=true), so ours win.
# The sequencer picks each run's kernel with grub-reboot (needs GRUB_DEFAULT=saved).
# shellcheck source=../harness/x86/params-x86.env
. "$REPO/harness/x86/params-x86.env"      # REQUIRED_CMDLINE (kernel parity, user decision 2026-11-21)
cp -n /etc/default/grub /etc/default/grub.bak-rtstudy
mkdir -p /etc/default/grub.d
cat > /etc/default/grub.d/99-rtstudy.cfg <<EOF
# x86 replication (setup/x86-setup.sh); read last, so these values win.
GRUB_DEFAULT=saved
GRUB_TIMEOUT_STYLE=menu
GRUB_TIMEOUT=5
GRUB_DISABLE_OS_PROBER=false
GRUB_CMDLINE_LINUX="\${GRUB_CMDLINE_LINUX} $REQUIRED_CMDLINE"
EOF
ls -l /etc/default/grub.d/; tail -n +1 /etc/default/grub.d/*.cfg
update-grub
grep -o "gnulinux-6.12.105-[a-z]*-v2-advanced-[0-9a-f-]*" /boot/grub/grub.cfg | sort -u
for m in rt preempt voluntary; do   # every study kernel entry must boot with the parity tokens
  n=$(grep -E "^[[:space:]]*linux[[:space:]]+/boot/vmlinuz-6\.12\.105-$m-v2 " /boot/grub/grub.cfg \
      | grep -c -- "$REQUIRED_CMDLINE" || true)
  (( n >= 1 )) || { echo "GRUB entries for $m lack '$REQUIRED_CMDLINE'"; exit 1; }
  echo "$m: $n GRUB entries with '$REQUIRED_CMDLINE'"
done
grep -E "^menuentry 'Windows" /boot/grub/grub.cfg || echo "NOTE: no Windows entry found by os-prober"

echo "== ROS 2 apt source and study packages =="
apt-get update -q
apt-get install -y -q curl ca-certificates software-properties-common
add-apt-repository -y universe
if ! dpkg-query -W ros2-apt-source >/dev/null 2>&1; then
  if [[ -n "${ROS_APT_SOURCE_DEB:-}" && -f "$ROS_APT_SOURCE_DEB" ]]; then
    # Supplied locally (x86-bootstrap.sh, from the USB stick).
    cp "$ROS_APT_SOURCE_DEB" /tmp/ros2-apt-source.deb
  else
    # Latest release tag from the github.com redirect (not the rate-limited API).
    VER=$(curl -fsSLI -o /dev/null -w '%{url_effective}' \
          https://github.com/ros-infrastructure/ros-apt-source/releases/latest || true)
    VER=${VER##*/}
    [[ "$VER" =~ ^[0-9]+\.[0-9]+\.[0-9]+$ ]] || { echo "could not find the ros-apt-source release"; exit 1; }
    . /etc/os-release
    curl -fsSL -o /tmp/ros2-apt-source.deb \
      "https://github.com/ros-infrastructure/ros-apt-source/releases/download/${VER}/ros2-apt-source_${VER}.${UBUNTU_CODENAME}_all.deb"
  fi
  apt-get install -y -q /tmp/ros2-apt-source.deb
fi
apt-get update -q
apt-get install -y -q --no-install-recommends \
  ros-jazzy-ros-base ros-dev-tools \
  rt-tests stress-ng libgpiod-dev \
  build-essential cmake pkg-config python3 rfkill efibootmgr

echo "== build ros2_loop into /opt/rtstudy/ws =="
mkdir -p /opt/rtstudy/ws/src
rm -rf /opt/rtstudy/ws/src/ros2_loop
cp -r "$REPO/workloads/ros2_loop" /opt/rtstudy/ws/src/
set +u
# shellcheck disable=SC1091
. /opt/ros/jazzy/setup.bash
set -u
(cd /opt/rtstudy/ws && colcon build --event-handlers console_direct+ --cmake-args -DCMAKE_BUILD_TYPE=Release)

echo "== harness =="
install -d /opt/rtstudy/harness-x86 /var/lib/rtstudy-x86/runs /var/lib/rtstudy-x86/seq
install -m 755 "$REPO"/harness/x86/*.sh /opt/rtstudy/harness-x86/
install -m 644 "$REPO"/harness/x86/params-x86.env /opt/rtstudy/harness-x86/
install -m 644 "$REPO"/harness/x86/rtx86-seq.service /etc/systemd/system/
systemctl daemon-reload
systemctl enable rtx86-seq.service   # idle until /var/lib/rtstudy-x86/seq/ACTIVE exists
sha256sum /opt/rtstudy/harness-x86/*

echo "== versions =="
{
  echo "# x86 testbed package versions, $(date -Is)"
  echo "kernel_running=$(uname -r)"
  . /etc/os-release; echo "os=$PRETTY_NAME"
  echo "cpu=$(grep -m1 '^model name' /proc/cpuinfo | cut -d: -f2- | sed 's/^ *//')"
  echo "bios=$(cat /sys/class/dmi/id/bios_version 2>/dev/null)"
  dpkg-query -W -f '${Package}=${Version}\n' \
    linux-image-6.12.105-rt-v2 linux-image-6.12.105-preempt-v2 linux-image-6.12.105-voluntary-v2 \
    ros-jazzy-ros-base ros-jazzy-rclcpp ros-jazzy-rmw-fastrtps-cpp ros-jazzy-std-msgs \
    rt-tests stress-ng libgpiod-dev gcc g++ cmake python3-colcon-common-extensions \
    ros2-apt-source 2>/dev/null || true
  echo "# held:"; apt-mark showhold
  echo "# GRUB settings (files read in this order; the drop-in 99-rtstudy.cfg wins):"
  grep -HE '^GRUB_(DEFAULT|TIMEOUT|TIMEOUT_STYLE|DISABLE_OS_PROBER|CMDLINE_LINUX)' /etc/default/grub /etc/default/grub.d/*.cfg || true
  echo "# GRUB linux lines of the study kernels:"
  grep -E '^[[:space:]]*linux[[:space:]]+/boot/vmlinuz-6\.12\.105-' /boot/grub/grub.cfg | sed 's/^[[:space:]]*//' | sort -u || true
} | tee "$OUT/versions.txt"
echo "DONE"
