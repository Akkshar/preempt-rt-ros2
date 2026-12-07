#!/usr/bin/env bash
# One-time software setup of the Pi 5 testbed (Ubuntu 24.04 arm64, NVMe).
# Runs on the Pi as root:  sudo bash pi-setup.sh <out-dir>
#
# Installs only what the study needs; no `apt upgrade`, never `autoremove`.
# Holds Ubuntu's kernel/boot packages so an update cannot rewrite
# /boot/firmware mid-study (the study kernels are booted via config.txt).
# Writes the exact versions of everything relevant to <out-dir>/versions.txt.
set -euo pipefail
OUT="${1:?usage: pi-setup.sh <out-dir>}"
mkdir -p "$OUT"
export DEBIAN_FRONTEND=noninteractive

echo "== clock (NTP via the hotspot) =="
timedatectl set-ntp true
for _ in $(seq 1 30); do
  [[ "$(timedatectl show -p NTPSynchronized --value)" == yes ]] && break
  sleep 2
done
timedatectl | grep -E 'Local time|synchronized'

echo "== disable automatic updates (testbed: no background package activity, no surprise kernel updates) =="
# Observed 2026-10-08 and 2026-10-10: unattended-upgrades tried to install
# linux-image-raspi as soon as the Pi had internet. Reversible with systemctl enable.
systemctl disable --now unattended-upgrades.service apt-daily.timer apt-daily-upgrade.timer 2>/dev/null || true
systemctl stop apt-daily.service apt-daily-upgrade.service 2>/dev/null || true
echo "waiting for any running dpkg/apt to release its lock"
while fuser /var/lib/dpkg/lock-frontend /var/lib/dpkg/lock >/dev/null 2>&1; do sleep 5; done
# is-enabled exits non-zero for "disabled" (the wanted state): informational only.
systemctl is-enabled unattended-upgrades.service apt-daily.timer apt-daily-upgrade.timer 2>&1 | paste -sd' ' || true

echo "== hold distro kernel/boot packages =="
held=()
for p in linux-raspi linux-image-raspi linux-headers-raspi linux-firmware-raspi flash-kernel; do
  dpkg-query -W "$p" >/dev/null 2>&1 && held+=("$p")
done
(( ${#held[@]} )) && apt-mark hold "${held[@]}"

echo "== ROS 2 apt source (ros-infrastructure/ros-apt-source) =="
apt-get update -q
apt-get install -y -q curl ca-certificates software-properties-common
add-apt-repository -y universe
if ! dpkg-query -W ros2-apt-source >/dev/null 2>&1; then
  VER=$(curl -fsSL https://api.github.com/repos/ros-infrastructure/ros-apt-source/releases/latest \
        | grep -F '"tag_name"' | awk -F'"' '{print $4}')
  . /etc/os-release
  curl -fsSL -o /tmp/ros2-apt-source.deb \
    "https://github.com/ros-infrastructure/ros-apt-source/releases/download/${VER}/ros2-apt-source_${VER}.${UBUNTU_CODENAME}_all.deb"
  apt-get install -y -q /tmp/ros2-apt-source.deb
fi
apt-get update -q

echo "== study packages =="
apt-get install -y -q --no-install-recommends \
  ros-jazzy-ros-base ros-dev-tools \
  rt-tests stress-ng libgpiod-dev gpiod i2c-tools \
  build-essential cmake pkg-config python3 rfkill

echo "== versions =="
{
  echo "# Pi testbed package versions, $(date -Is)"
  echo "kernel_running=$(uname -r)"
  . /etc/os-release; echo "os=$PRETTY_NAME"
  dpkg-query -W -f '${Package}=${Version}\n' \
    ros-jazzy-ros-base ros-jazzy-rclcpp ros-jazzy-rmw-fastrtps-cpp ros-jazzy-std-msgs \
    rt-tests stress-ng libgpiod-dev libgpiod2 gpiod i2c-tools gcc g++ cmake \
    python3-colcon-common-extensions ros2-apt-source 2>/dev/null || true  # a missing name must not abort
  echo "# held:"; apt-mark showhold
} | tee "$OUT/versions.txt"
echo "DONE"
