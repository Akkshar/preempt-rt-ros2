#!/usr/bin/env bash
# Restart the x86 study after the stalled first attempt (2026-11-22), in one sitting, logged in on
# the laptop's Ubuntu (reach it with ESC -> ubuntu), charger in, phone hotspot on:
#   sudo mount /dev/disk/by-label/UBUNTU-SERV /mnt && sudo bash /mnt/rtx86/x86-restart.sh
# 1. pause the old sequence (keeps nothing running), 2. collect all evidence to the stick, 3. archive
# attempt 1 (its runs are kept, not counted: user decision "start fresh"), 4. install kexec-tools,
# 5. write the correct local time into the hardware clock, 6. install the harness from the stick
# (kernels switched with kexec: user decision 2026-11-22), 7. note the room, 8. arm the boot-time
# check and kexec into PREEMPT. Then x86-check.sh verifies the kexec, does a 60 s-phase check run
# and, if clean, starts all 30 runs fresh. Do not touch the laptop after step 8.
# Deviation X2 (2026-11-29): run x86-x2-apply.sh once and reboot first. Step 6 stops unless this boot
# has the X2 command line and nouveau is not loaded (the screen then survives the kexec). Step 4
# needs the internet only if kexec-tools is not installed yet.
set -euo pipefail
STICK="$(cd "$(dirname "$0")" && pwd)"
LOGS="$STICK/logs"; mkdir -p "$LOGS"
LOG="$LOGS/restart-$(date +%Y%m%dT%H%M%S).log"
exec > >(tee -a "$LOG") 2>&1
[[ $EUID -eq 0 ]] || { echo "run with sudo"; exit 1; }
step() { echo; echo "== $* ($(date -Is))"; sync; }
L=/var/lib/rtstudy-x86; S=$L/seq

step "1. pause the old sequence"
rm -f "$S/ACTIVE"
systemctl stop rtx86-seq.service 2>/dev/null || true
for u in $(systemctl list-units --plain --no-legend 'rtx86-*' 'rtx86wd-*' | awk '{print $1}'); do
  case "$u" in rtx86-seq.service|rtx86-dryrun.service|rtx86-check.service) continue ;; esac
  echo "stopping $u"; systemctl stop "$u" || true
done

step "2. evidence to the stick"
echo "--- sequencer log (attempt 1):"; cat "$S/seq.log" 2>/dev/null || echo "(none)"
echo "--- runs:"
for r in "$L"/runs/*/; do [[ -d "$r" ]] && printf '%-58s %s\n' "$(basename "$r")" "$(cat "$r/STATUS" 2>/dev/null || echo 'no STATUS')"; done
echo "--- boots:"; journalctl --list-boots --no-pager | tail -n 25
echo "--- firmware boot entries:"; efibootmgr | grep -E '^Boot'
bash "$STICK/x86-collect.sh" > /dev/null 2>&1 || true
echo "collected to $(ls -d "$LOGS"/collect-* | tail -1)"

step "3. archive attempt 1 (kept, not counted)"
A="$L/attempt1-$(date +%Y%m%dT%H%M%S)"; mkdir -p "$A/runs"
[[ -d "$S" ]] && mv "$S" "$A/seq"
for r in "$L"/runs/x86-*/; do [[ -d "$r" ]] && mv "$r" "$A/runs/"; done
echo "archived to $A: $(ls "$A/runs" | wc -l) run directories"

step "4. kexec-tools (internet only if not installed yet)"
rfkill unblock all 2>/dev/null || true
if command -v kexec >/dev/null; then
  echo "kexec-tools already installed"
else
  for _ in $(seq 1 30); do getent hosts archive.ubuntu.com >/dev/null 2>&1 && break; sleep 2; done
  getent hosts archive.ubuntu.com >/dev/null || { echo "STOP: no internet (turn on the hotspot) and run again"; exit 1; }
  echo 'kexec-tools kexec-tools/load_kexec boolean false' | debconf-set-selections
  apt-get update -q || true
  DEBIAN_FRONTEND=noninteractive apt-get install -y -q kexec-tools
  # hwclock lives in util-linux-extra (universe), not on Ubuntu Server 24.04 by default; optional.
  DEBIAN_FRONTEND=noninteractive apt-get install -y -q util-linux-extra || echo "util-linux-extra not installed (timedated is used instead)"
fi
kexec --version

step "5. hardware clock = correct local time (Windows and Ubuntu both read it as India time)"
timedatectl set-ntp true || true
for _ in $(seq 1 45); do [[ "$(timedatectl show -p NTPSynchronized --value)" == yes ]] && break; sleep 2; done
if [[ "$(timedatectl show -p NTPSynchronized --value)" == yes ]]; then
  # Never fatal: a wrong RTC only affects timestamps. timedated writes the RTC from the system clock
  # whenever LocalRTC changes (setting the current value is a no-op, hence 0 then 1).
  if command -v hwclock >/dev/null; then hwclock --systohc --localtime
  else timedatectl set-local-rtc 0 && timedatectl set-local-rtc 1; fi \
    && echo "RTC written from NTP time (compare 'RTC time' with 'Local time' below)" \
    || { timedatectl set-local-rtc 1 || true; echo "WARNING: could not write the hardware clock; left as it is"; }
else
  echo "WARNING: NTP not synchronised; hardware clock left as it is"
fi
timedatectl | sed 's/^/  /'

step "6. harness from the stick"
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
X86_SEQ_DRY=1 /opt/rtstudy/harness-x86/kexec-into.sh "${KERNEL_VERSION}-preempt${KERNEL_RELEASE_SUFFIX}"
# X2: this boot must already have the X2 command line, so nouveau never touched the GPU.
for tok in $REQUIRED_CMDLINE; do
  [[ " $(cat /proc/cmdline) " == *" $tok "* ]] \
    || { echo "STOP: this boot lacks $tok. Run x86-x2-apply.sh, reboot, then run this again."; exit 1; }
done
if grep -q '^nouveau ' /proc/modules; then
  echo "STOP: nouveau is loaded. Run x86-x2-apply.sh, reboot, then run this again."; exit 1
fi
echo "ok: this boot has '$REQUIRED_CMDLINE' and nouveau is not loaded"

step "7. room state (recorded with the sequence)"
read -r -p "Ceiling fan on/off? " FAN </dev/tty
read -r -p "AC on/off (and set temperature if on)? " AC </dev/tty
read -r -p "Window open/closed? " WIN </dev/tty
mkdir -p "$S"
printf 'noted=%s\nfan=%s\nac=%s\nwindow=%s\n' "$(date -Is)" "$FAN" "$AC" "$WIN" | tee "$S/room-start.env"

step "8. arm the boot-time check and start PREEMPT with kexec"
install -m 755 "$REPO/setup/x86-check.sh" /opt/rtstudy/x86-check.sh
cat > /etc/systemd/system/rtx86-check.service <<'EOF'
[Unit]
Description=x86 final check (kexec kernel switch, 60 s check run, then start the rounds)
After=multi-user.target
ConditionPathExists=/var/lib/rtstudy-x86/check/PENDING

[Service]
Type=oneshot
ExecStart=/opt/rtstudy/x86-check.sh
TimeoutStartSec=infinity

[Install]
WantedBy=multi-user.target
EOF
mkdir -p "$L/check"; rm -f "$L/check"/*
echo "${KERNEL_VERSION}-preempt${KERNEL_RELEASE_SUFFIX}" > "$L/check/EXPECT"
touch "$L/check/PENDING"
systemctl daemon-reload; systemctl enable rtx86-check.service
grub-editenv /boot/grub/grubenv unset next_entry
step "READY"
echo "Press Enter: the laptop switches to the PREEMPT kernel (screen goes dark, then a login prompt)."
echo "From then on DO NOT TOUCH it and do not log in. It checks itself (~10 min), then runs all 30"
echo "runs (~13 h), copies the results to this stick and restarts (into Windows)."
echo "After ~15 min LOOK at the screen without touching anything: it shows either"
echo "'RTX86 CHECK OK' (then a line per run) or 'RTX86 CHECK FAILED' (then nothing will run)."
sync
read -r -p "Press Enter to start. " _ </dev/tty
/opt/rtstudy/harness-x86/kexec-into.sh "${KERNEL_VERSION}-preempt${KERNEL_RELEASE_SUFFIX}"
