# Experiment sequence, 26-29 November 2026

Status: **AGREED 2026-11-26 02:39 IST.** The user asked in chat: "make a sequence since I'll be
here the entire time so keep everything going and keep me updated on it all". They then chose:
- "Yes, run it" (E2 throttled with the reduced option, 10 runs per kernel);
- "Yes, download now" (the E2 source, over the iPhone hotspot);
- "Yes, I sleep in the day" (throttled runs at night).

This orders the journal-extension experiments (`paper/journal-extension-plan.md`, section 3a) into
one sequence. It changes no rule. Every block below still needs:
- its own analysis rule, agreed in chat before any of its data;
- a one-line approval in chat when it starts (CLAUDE.md), with the room state;
- an ask before every sudo command on the Pi;
- for throttled runs, the user present and awake.

Times are IST estimates from the campaign's run cadence: cooled about 25 min per run, throttled
about 29 min, iomix-check at most 12.2 min (check 2's longest start-to-start gap). The sequence
moves when a block runs long; blocks never overlap, and nothing contacts the Pi during a run.

**Sudo approval for E2 (user in chat, 2026-11-26 02:52 IST: "Agree to the E2 rule and take my sudo
now itself").** It covers these Pi steps and nothing else, all after E3 part 1 has ended and been
pulled:
1. `sudo bash install-e2.sh`;
2. deploying D5 (`switch-kernel.sh`) to `/opt/rtstudy/harness`, keeping a dated backup;
3. the one-time `tryboot` reboot;
4. the `sudo -n switch-kernel.sh` calls that `chain.py` makes between the E2 sub-blocks.

The later blocks' sudo steps (E4's `temp_limit`, E5a's `cmdline.txt`) are asked for when they
come.

**Revision 1 (2026-11-26 ~03:00 IST, user in chat).** The user's answers:
- "Asleep by ~06:00" and "No, I'll sleep earlier" (than 08:30);
- "Fan only, AC off" for the day;
- "Approve both (a) and (b)";
- "Agree" to `paper/e3-part2-rule.md`.

E2's first boot needs someone who can power-cycle the Pi, so it waits until the user is up.
Thursday morning therefore becomes:
1. **When E3 part 1 ends:** detect the end without contacting the Pi (its Wi-Fi address answers
   only after cleanup), or else wait until 07:30. Then pull and analyse.
2. **About 07:00-12:30: E3 part 2 on PREEMPT** (`sudo -n switch-kernel.sh preempt`, approved under
   (b)). 25 runs, unattended.
3. **When the user is up:** E2 install, first boot through `tryboot` and gate 2. Then the E2 pilot,
   and the E2 cooled first half if both pilot runs are VALID (approved under (a)).

E2 throttled stays at night (attended). E2's cooled halves move to the next unattended day slots.
E1 keeps the night of 27→28. The rest shifts later by about half a day. The table below is the
original plan.

## Timeline

| When (estimate) | Block | Pi | User | Gate before the next block |
|---|---|---|---|---|
| Thu 01:16-06:21 | **E3 part 1 main**, 25 runs (running) | iomix-check, standalone | none | none (no contact before 07:30) |
| Thu 02:40-07:30 | **Laptop prep:** E2 kernel source, patch, build; E2 and E4 rules; harness changes | untouched | none | E2 gate 1: the patch applies, `CONFIG_PREEMPT_RT=y` survives |
| Thu 07:30-08:15 | **E3 part 1 results:** pull, analyse, report, commit | read only | read the report | none |
| Thu 08:15-09:30 | **E2 install** and first boot through `tryboot` (a failed boot falls back to the normal config on the next power cycle) | sudo ×3 | present | E2 gate 2: boots, v2 boot check passes, GPIO line and ROS 2 loop work |
| Thu 09:30-10:30 | **E2 pilot:** 1 cooled run per kernel (not counted) | campaign | none | valid runs on both kernels, analyser capture complete |
| Thu 10:30-20:00 | **E2 cooled, first half:** about 22 runs, kernels alternating in sub-blocks | campaign | none (sleep) | none |
| Thu 20:00-Fri 06:00 | **E2 throttled:** 20 runs (10 per kernel, the plan's reduced option), alternating | campaign | **present, awake** | none |
| Fri 06:00-14:00 | **E2 cooled, second half:** the remaining runs to 20 per kernel | campaign | none (sleep) | none |
| Fri 14:00-19:30 | **E3 part 2:** iomix variants on the PREEMPT kernel; design set after part 1's result | iomix-check, standalone | none | none |
| Fri ~20:00-Sat ~09:00 | **E1 x86** on the laptop (Ubuntu, `paper/x86-rule.md`) | idle, Ethernet unplugged | start and end | x86 data checked from Windows |
| Sat, then nights | **E4 pilot** (temp_limit 65 and 60, 2 throttled runs each), then **E4 main** (30 runs, about 15 h) | campaign | **present, awake** | E4 gate: median ARM clock clearly below 2,185-2,240 MHz |
| any free unattended slot | **E5a** CPU isolation, 20 cooled runs, about 8 h | campaign | none | isolation verified in `/proc/cmdline` |

Totals (estimates): E2 cooled about 17 h, E2 throttled about 10 h, E3 part 2 about 5 h, E4 about
17 h, E5a about 8 h, E1 about 13 h on the laptop.

## Notes

- **E2 kernel (option E2b).** The Raspberry Pi vendor tree `rpi-6.6.y` is at 6.6.78 (Makefile,
  checked 2026-11-26), and kernel.org has `patch-6.6.78-rt51.patch.xz` for exactly that sublevel.
  It is built with `kernel/build.sh`'s options from that tree's `bcm2712_defconfig`. The 6.6 kernel
  gets its own device tree and overlays in `/boot/firmware/e2/` (`os_prefix`), so the three 6.12
  kernels' files are untouched.
- **Harness changes for E2** (committed before E2 data): `switch-kernel.sh` and `chain.py` learn the
  E2 kernel; a new install script for it.
- **Harness changes for E4:** `params.env` is frozen, so E4 uses its own params file per limit, and
  a small script sets `temp_limit` with a backup (sudo). While a limit below 70 is set, no cooled
  run happens: cooled runs peak near 64 °C.
- **E1 night.** The Pi runs nothing, and its Ethernet cable is unplugged, so no packets reach the
  laptop under test.
- **Fallback.** If E2 gate 1 or 2 fails, E2 waits (option E2a needs the user's Ubuntu Pro attach),
  and the slot goes to E3 part 2 and E5a.
- **Updates.** A chat message (and a phone notification) at each block start, end, gate and problem.

**Revision 2 (2026-11-26 ~21:57 IST, user in chat before sleeping, unavailable 22:00-06:00).**
- "Yes, start it": the E2 cooled second half (`e2-cooled-2-order.txt`: K66, K612, K612, K66)
  starts unattended as soon as the first half ends (expected 03:15-04:30, ending about
  12:30-13:30).
- "Resume once": if a sub-block stops on its attempt budget (8 attempts without 5 VALID), it is
  restarted once with `--resume`, only when all its failed runs failed on the analyser capture.
  It is never restarted after a temperature abort, throttling, or a Pi that does not come back.
- "Yes, unchanged": the room stays fan on, AC off, window closed all night and into the morning.
- "Only real problems": phone notifications only if a block stops, a run aborts, or the Pi is
  lost.

A laptop-side script (scratchpad `e2_night.py`, started 21:57) waits for the first-half chain and
applies exactly these rules, so the second half does not depend on a new command at night. The E2
throttled runs wait for a night when the user is awake.

**Revision 3 (2026-11-27 ~13:20 IST, user in chat).** The user asked: "plan everything for the x86
replication as well tonight because I'd like to finish that". Asked when E1 should start, they
chose "Game first, then E1". So tonight runs:
1. **E2 cooled second half to its end.** It started 12:28 and is expected to end around 21:00, or
   about 21:30 with one or two re-runs. There is no gaming on the laptop while E2 runs (the
   analyser capture). The last blocks are committed before anything else happens.
2. **The laptop is free for the user** until they say they are done.
3. **E1 x86** (`paper/x86-rule.md`, deviation X1), started by the user from the laptop's Ubuntu
   with `sudo bash /mnt/rtx86/x86-restart.sh` from the UBUNTU-SERV stick. It takes about 13 h from
   the start, plus about 15 min for the boot-time check. Per run: 180 s settle, two 600 s phases,
   60 s grace, the kexec, and a start at 60 °C or below.
   - **Stick verified (2026-11-27 13:12-13:20).** `repo.tar` is commit `82c68c2`, its sha256 checks
     OK, and `x86-restart.sh` is identical to the repo's. There is no change to `harness/x86/` or
     `setup/` since `82c68c2`, and the stick has 25 GB free.
   - **Conditions.** The Pi is idle on K66 with its Ethernet cable unplugged. The laptop is on
     mains, and the stick stays plugged in. The iPhone hotspot is on for kexec-tools and NTP, and
     can go off after "RTX86 CHECK OK". The room is recorded by the script and stays steady.
   - **No monitoring.** This session runs on Windows, so nothing watches E1 until the laptop
     returns to Windows. Then the results are pulled from the stick and analysed by the x86 rule.

The E2 throttled runs (attended) move to a later night.
