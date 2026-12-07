# x86 replication: harness and operator steps

Design: `paper/x86-replication-plan.md`. Analysis rule: `paper/x86-rule.md` (PROPOSED).

| File | Role |
|---|---|
| `params-x86.env` | every x86 run parameter (FROZEN 2026-11-22: turbo off, abort 95 C, start <= 60 C) |
| `run-x86.sh` | one run: record, quiesce, governor, start temperature, watchdog, phase 1, phase 2, validity, checksums |
| `watchdog-x86.sh` | 0.5 s telemetry (package temp, CPU frequency, RAPL, throttle counts, mains) and the 95 C abort |
| `x86-paths.sh` | sysfs lookups by name (shared) |
| `seq-x86.sh` + `rtx86-seq.service` | one run per boot, rounds of three, next kernel via `kexec-into.sh` (deviation X1; until attempt 1: `grub-reboot` and a firmware reboot) |
| `kexec-into.sh` | start a kernel with kexec, command line copied from its normal GRUB linux line (parity options included) |
| `../../setup/x86-setup.sh` | one-time setup of the fresh Ubuntu install (kernels, GRUB drop-in with the kernel-parity options, ROS 2, build, harness) |
| `../../setup/x86-bootstrap.sh` + `x86-dryrun.sh` | run from the USB stick: finish the half-done install, run `x86-setup.sh`, arm and run the one-time dry run |
| `../../setup/x86-start-seq.sh` | start the rounds only if kexec-tools, each kernel/initrd with its GRUB parity line, the running cmdline, FROZEN params, position and mains are right; sets ACTIVE and kexecs into position's kernel (clears ACTIVE if the kexec fails) |
| `../../setup/x86-restart.sh` + `x86-check.sh` | from the stick, one sitting: pause and collect attempt 1, archive it, install kexec-tools, write local time to the RTC, install the harness, note the room, kexec into PREEMPT; the boot-time check verifies the switch and a 60 s-phase run, then starts all 30 runs (banners on tty1) |
| `../../setup/x86-collect.sh`, `x86-pause.sh`, `x86-dryrun-now.sh` | evidence collection (read-only), pause keeping the position, foreground dry run |
| `../../setup/x86-bootorder.ps1` | Windows, as administrator: put the ubuntu firmware entry first (or `-Restore`). Not needed with kexec; the firmware did not keep the order anyway |
| `../../setup/x86-charge-cap.sh` | laptop maintenance after E1, from the stick: caps the battery at 80 % on every boot and kexec (asus-wmi resets the firmware limit to 100 each time); `--remove` undoes it. Test: `setup/tests/test-charge-cap.sh` (WSL, no root) |
| `tests/test-x86.sh` | WSL test as root (fake sysfs, stand-ins for systemd; needs ~/rt-study/ros_ws built): all passing on 2026-11-22, incl. the kernel-parity INVALID case |

## Operator steps (the user)

Each step is safe to stop after. Steps 1-3 are done (2026-11-21): 67.0 GiB unallocated after C:
from a Linux shrink, since Windows' own shrink was limited to 7.9 GiB; details in
`paper/x86-replication-plan.md` item 4. The KIOXIA now holds the Ubuntu Server installer.

1. **Check how far Windows can shrink C:** (read-only). Open PowerShell **as administrator** and run
   `Get-PartitionSupportedSize -DriveLetter C`. Shrinkable space = current size minus `SizeMin`.
   The study needs about **30 GB** (Ubuntu Server, ROS 2, the build, 30 runs). On 2026-10-15
   Windows allowed only 8,121 MB (an unmovable `$Mft::$BITMAP` near the end of C:), so this decides
   the path: if it now allows at least 30 GB, shrink in Disk Management (Windows' own tool) and
   leave the space unallocated; if not, stop and decide together (options: the installer's NTFS
   resize, or a smaller study install).
2. **Installer stick.** Use a stick that holds nothing you need: flashing erases it. Not the
   "Akkshar" stick (it holds your `Clips` folder and the 2026-11-02 backup). The KIOXIA (Pi recovery
   stick) is fine: its image is backed up twice and can be written back after the install. Flash
   `ubuntu-24.04.5-live-server-amd64.iso` with Rufus (GPT, UEFI, ISO mode).
3. **Firmware:** Secure Boot is already off (needed: the study kernels are unsigned); Fast Startup
   is off and there is no hibernation file. Nothing to change.
4. **Install** (laptop on mains): boot the stick (ESC at power-on for the boot menu), choose
   *Ubuntu Server (minimized not needed)*, custom storage layout, install into the **unallocated
   space only** (ext4 `/`; reuse the existing EFI partition, do not format it). Never touch the
   RESTORE or MYASUS partitions. Enable OpenSSH server.
5. **Setup** (on the new Ubuntu, with internet): clone the repo from the bundle on the Akkshar stick,
   unpack the x86 kernel tar from the same backup, then
   `sudo bash setup/x86-setup.sh ~/x86-setup <repo> <out-x86-dir>`.
6. **Dry run** (done 2026-11-21, VALID), params FROZEN and `paper/x86-rule.md` AGREED (2026-11-22).
   **Start / restart the rounds** (deviation X1): ESC -> ubuntu, log in, then from the stick
   `sudo mount /dev/disk/by-label/UBUNTU-SERV /mnt && sudo bash /mnt/rtx86/x86-restart.sh`. After
   the final Enter, do not touch the laptop; after ~15 min the screen shows "RTX86 CHECK OK" or
   "RTX86 CHECK FAILED". The 10 rounds take about 13 h; the room should stay steady. At the end the
   results are copied to the stick and the laptop restarts (into Windows).
   Steps 4-5 as done on 2026-11-21: see `paper/x86-replication-plan.md` item 4 ("Install").
