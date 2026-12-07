# Harness

Status: **in use** since the October campaign (written 2026-10-09; `params.env` frozen 2026-10-21,
tag `params-frozen-2026-10-21`). Pre-freeze notes below are kept as history.

| File | Runs on | Role |
|---|---|---|
| `params.env` | both | Every run parameter. Frozen after the pilot; never edited during a campaign. |
| `run.sh` | Pi, root, transient systemd unit `rtrun-<id>` | One run: preflight record, quiesce, governor, cool-down gate, fan, watchdog, phase 1 (stress-ng + cyclictest), phase 2 (stress-ng + ROS 2 loop), validity, checksums. |
| `watchdog.sh` | Pi, root, own unit `rtwd-<id>` | Telemetry every 0.5 s; abort at 85 C; any exit stops the benchmark and re-enables the thermal zone. |
| `switch-kernel.sh` | Pi, root | Rewrites the `kernel=` line from a whitelist, backs up config.txt, reboots. |
| `campaign.py` | laptop | Runs a block; silent during measurement phases; pulls results into `data/raw/<block>/` and verifies checksums. |

Pi install layout (to be created in Phase B, with approval): `/opt/rtstudy/harness/`
(this directory), `/opt/rtstudy/ws/` (colcon workspace with `workloads/ros2_loop`),
run output in `/var/lib/rtstudy/runs/<run_id>/`.

Laptop toolchain (installed 2026-10-09, Windows 11):
- sigrok-cli 0.7.2 (stable, x86_64 installer from sigrok.org, unsigned upstream;
  sha256 `27ddf838c992381f3d9c52ad9d5a7ec7db382d9aea1905d44538a7c7bd368446`),
  `C:\Program Files\sigrok\sigrok-cli\`. Supports `fx2lafw`.
- PulseView 0.4.2 (winget `Sigrok.PulseView`, hash verified by winget), `C:\Program Files (x86)\sigrok\PulseView\`.
  Both folders include Zadig: the analyser needs the WinUSB driver installed with it once.
- Logic analyser: 24 MHz 8-ch FX2 clone, USB `VID_0925&PID_3881` ("Saleae Logic"), WinUSB via
  Zadig (2026-10-10). sigrok uploads fx2lafw firmware on first use and the device re-enumerates
  as "fx2lafw" with the same VID/PID; WinUSB applies to both. Plug directly into a laptop USB-A
  port (not the hub). Unconnected inputs read a steady 1 (no noise). VCD from libsigrok 0.5.2
  uses a 10 ns timescale at 4 MHz. NOTE: the first cable tried was charge-only (LED on, no
  enumeration) — label the working data cable and keep it with the analyser.
- Python 3.12.14 (uv-managed) for `campaign.py` and `analysis/` (standard library only):
  `C:\Users\user\.local\bin\python3.12.exe harness\campaign.py <block.json>`.
- OpenSSH client (Windows built-in) for ssh/scp.
- WSL Ubuntu 24.04 (build/test only): ROS 2 Jazzy ros-base, rt-tests 2.5, stress-ng 0.17.06,
  shellcheck 0.9.0, python3-matplotlib 3.6.3, numpy 1.26.4.

Checked so far (WSL, Ubuntu 24.04 + ROS 2 Jazzy, timings meaningless there):
- All shell scripts pass `shellcheck -x` at every severity.
- `ros2_loop` builds with no warnings against rclcpp 28.1.22 and libgpiod 1.6.3.
- loop -> sink -> CSV -> `analysis/derive.py` works end to end.
- cyclictest histogram parser verified against real rt-tests 2.5 output.
- VCD parser verified against a synthetic capture with one known 750 ns late edge.

## Logic analyser wiring (GPIO27, since 2026-10-11)

Analyser **CH1** (= sigrok D0) → Pi **pin 13** (GPIO27); analyser **GND** (label "CND") → Pi
**pin 9** (GND). Pin 1 is on the inner row at the end away from the USB/Ethernet ports.

**Rule: verify wiring passively before any output is driven.** With the Pi idle:
1. `sudo gpioget -B pull-up gpiochip15 27` must read **1**. A 0 means the pin is tied to
   ground (e.g. analyser GND on the signal pin): stop, rewire.
2. Hold the pull-up with `sudo timeout 3 gpiomon -B pull-up gpiochip15 27` while capturing D0:
   D0 must go high for that window. Only then drive the pin as an output.

**Incident 2026-10-11:** GPIO17 (pin 11) was driven high/toggled while the analyser's GND
lead was on pin 11 (CH1 and GND swapped at the header). Afterwards GPIO17 reads 0 even with
its pull-up and nothing attached (GPIO22/27 normal): treated as damaged and retired. Nothing
had been measured with it. Rest of the Pi unaffected (Ethernet, USB, NVMe, other GPIOs OK).

## Pilot checklist (Phase C)

- [ ] Sink message loss: the WSL smoke test lost 812/5000 (VM artefact). On the Pi
      (2026-10-11, idle, no stress): 20000/20000, 5000/5000, and one 4995/5000.
      Re-check under stress-ng in the pilot; every run records ros_lost anyway.
- [x] Thermal zone `temp` still readable with the zone `disabled` (dry runs 2026-10-11: watchdog
      logged temperature every ~0.5 s with the zone disabled).
- [x] Harness dry run via campaign.py (2026-10-11, rt-v2, cooled, 60 s phases, HAT absent):
      grace period kept the laptop's last contact 61 s before phase 1; run VALID; all files
      pulled; cleanup restored zone/governor/Wi-Fi. Bugs found and fixed on the way: ROS 2
      aborts without HOME in a systemd unit; SHA256SUMS mode 0600; run.log line written after
      checksums; `lstrip("./")` in the verifier; stress-ng output written after checksums;
      fan RPM path (pwmfan is hwmon3 on v2, not hwmon2); `on_battery` true with no HAT.
- [x] Watchdog abort (ABORT_TEMP_C=48 test copy): fired at 49.6 C 6 s into phase 1, actions done
      in 61 ms, run ABORTED, zone re-enabled, stress-ng gone, campaign halts the block.
- [x] Fan RPM per state on the v2 kernels (`fan-rpm.sh`, 2026-10-11, rt-v2, idle): 0 / 2,675 /
      4,812 / 6,515 / 7,719 RPM for states 0-4. Cooled = state 4, throttled = state 0 (fan stopped).
      Under stress the watchdog logged ~8,060-8,200 RPM at state 4: re-check spread in the pilot.
- [x] Sink loss under stress, resolved by `qos-sweep.sh` (2026-10-11, rt-v2, cooled, 2 x 30 s per
      config, `data/raw/pilot-qos/qos-20261011T113910Z`, `analysis/qos_sweep.py`): middleware at
      normal priority lost 31-34 % (depth 10), 1.6-2.9 % (depth 1000), 10.6-13.4 % (best effort),
      with pub->sub p99 ~0.9-1.7 s. Middleware threads at SCHED_FIFO 70 (inherited from the main
      thread before rclcpp::init): 0/60,000 lost, pub->sub median ~110 us, p99 ~0.57-0.59 ms,
      max < 1.01 ms, at depth 10 or 1000. Loop wake p99.9 did not worsen (63-70 vs 78 us).
      Second sweep (`qos-20261011T115623Z`): FIFO 45 vs 70, 2 x 30 s each: both 0 lost,
      pub->sub median 102-124 us, p99 573-597 us, wake p99.9 61-71 us - indistinguishable.
      Chosen (PROPOSED in params.env): DDS_PRIO=45 (below the RT kernel's 60 irq threads at
      FIFO 50), QOS_DEPTH=10, reliable. Re-check on the PREEMPT and VOLUNTARY kernels in the pilot.
- [x] Analyser stream dropout (2026-10-11): in one dry run at 4 MHz sigrok reported "Device only
      sent 161472445 samples" (40.4 s of a 70 s capture; the trigger itself was correct). Not
      reproduced in 6 x 150 s captures with live 1 kHz toggling (3 at 4 MHz, 3 at 2 MHz: all
      complete, no gaps): ~1 dropout in ~30 min of total capture, cause unknown (host-side USB
      overrun is the known fx2lafw failure mode). Response: LA_SAMPLERATE=2m (0.5 us resolution,
      half the USB load); campaign.py marks a run INVALID "analyser capture incomplete" (and
      writes LA_INCOMPLETE) when sigrok reports a short capture or exits non-zero, so it is re-run.
      Keep other laptop activity light during campaign runs.
- [x] Confirmation dry run after the timing + middleware fixes (rt-v2, 60 s phases): VALID,
      0/60,000 messages lost, no wake spike (max 133 us), pub->sub median 103 us / p99 654 us.
- [x] Phase timing fixed (2026-10-11): stress-ng now starts RAMP_S=2 s before each measured
      phase and is stopped (SIGINT) after it; the sink outlives the loop. Before: the loop's last
      ~2 s ran unloaded, a 520 us wake spike coincided with stress-ng's exit, and the sink missed
      the last 1,031 messages (all contiguous at the end, none during measurement).
- [x] I2C 0x2d answering with zeros: it was the HAT. It had stayed mounted under the Pi (cells
      out, switch off) while the Pi ran on its own USB-C from 2026-10-10 ~15:30 until 2026-10-11
      ~18:05 IST; its MCU was back-powered through the pogo 5 V pin and answered with zeros. With
      the HAT physically removed, `i2cdetect -y 1` shows nothing at 0x2d. No under-voltage or NVMe
      drops in that period. **All pilot data from that window (fan calibration, QoS sweeps, dry
      runs, abort tests) was taken with the HAT mounted but unpowered.** The aborted block
      `pilot-throttled-nohat-1` was in fact HAT-mounted. Check the HAT works normally when the
      cells go back in. Analysis keeps treating bat_mV == 0 as "no gauge".
- [ ] Throttled condition actually throttles; does the 85 C abort fire during normal
      firmware throttling? (Decision for the user if it does.)
      **First answer (2026-10-11, `pilot-throttled-nohat-2`, rt-v2, HAT physically removed, study
      params, 2 x 600 s):** with the fan stopped and the current stress level the SoC rose from
      44 C to a peak of 79.85 C (~67 C at 5 min, ~75 C at 15 min, ~78 C at 20 min), throttle flags
      stayed 0x0, ARM clock stayed 2,400 MHz, no watchdog event. **It did not throttle.** Pi side
      VALID; 0/600,000 messages lost; analyser not connected ("No devices found"), so campaign.py
      marked the run INVALID for the hardware layer, as designed.
      **Open decision (user):** re-test on the final stack with the HAT back on (it blocks airflow
      and adds heat); if it still does not throttle, raise the stress level for ALL runs (same load
      in both conditions) rather than pre-heating or redefining "throttled".
      **Cooled at cpu-load 100** (`pilot-stress100-cooled-1`, rt-v2, HAT removed, 2 x 600 s):
      peak 61.2 C, flags 0x0, 2,400 MHz throughout, fan ~8,300 RPM -> the higher load keeps the
      cooled condition throttle-free. 0/600,000 lost; loop wake p99.9 73 us, max 236 us; analyser
      599,999/600,000 edges (first full 600 s capture with late arming).
      **Throttled at cpu-load 100** (`pilot-stress100-throttled-1`, attended): 46 -> peak 80.95 C;
      firmware flag 0x80000 ("soft temperature limit has occurred") first seen at 1,071 s of the
      1,200 s measurement; "currently throttled" (bit 2) never set; ARM clock 2,400 MHz in every
      sample; no watchdog event (the firmware limit acts at ~80 C, well below the 85 C abort).
      0/600,000 lost, loop p99.9 73 us, max 294 us, analyser complete. So even at full load the
      fan-off condition reaches the thermal limit only in the last ~2 minutes.
      **Decision at the final pilot (HAT on):** if throttling still starts late, pre-heat each
      throttled run under the stress load until the first thermal flag, then start the measured
      phases (pre-heat time = time to first throttle). Otherwise keep "fan stopped" as the condition.
      rtstats now counts bits 1-3 and 17-19 as thermal events (it had counted only bit 2).
      **Sticky-flag bug found 2026-10-14:** bits 16-19 stay set until reboot. The Pi still read
      0x80000 three days after that run, so `run.sh` would have marked every later cooled run
      INVALID and rtstats would have put time to first throttle at 0 s. Fixed (commit ba467d3):
      both count only bits 0-3 plus sticky bits newly set relative to `throttled_before`;
      `run.sh` also scans the watchdog samples since phase 1 (`throttled_run_flags`,
      `sticky_preset` in the manifest). A sticky bit already set hides a new event of that
      kind (0.5 s polls have never caught bit 3), so **throttled runs must follow a reboot**.
      **Throttled, matrixprod + iomix** (`pilot-mxiomix-throttled-1`, 2026-10-14, rt-v2, HAT
      removed, attended, rebooted first so flags 0x0, 2 x 600 s): start 41.9 C; 72.2 C at 300 s
      (vs 68.9 C with `--cpu-method all`), then a plateau: 74.9 / 78.2 / 77.1 C at 600 / 900 /
      1,200 s, peak 79.85 C. **No thermal flag at all**; ARM clock 2,400 MHz in every sample.
      0/600,000 lost, cyclictest max 139 us, loop wake p99.9 73.0 us / max 133 us, analyser
      599,999 edges. Reading (n = 1 each): with the fan stopped this stack settles at about the
      firmware soft limit (~80 C), so whether the flag appears depends on a degree or two, and in
      neither run did the clock drop. Pre-heat "until the first flag" (run.sh step 4b, commit
      eb8c869, default off) can therefore time out. **Open decision (user): what "throttled"
      means** - (a) rename to fan-off / hot and report that no frequency reduction occurred;
      (b) lower the firmware throttle point below 85 C via `temp_limit` in config.txt
      (UNVERIFIED whether Pi 5 firmware honours it; attended test needed); (c) see first
      whether the HAT-on stack runs hotter. The 85 C abort is a hard rule and stays.
      **User chose (c), 2026-10-21:** run the fan-off condition on the full HAT-on stack
      (attended, after a reboot) with the chosen profile, then decide what "throttled" means.
- [x] **DECIDED 2026-10-21 (user): matrixprod + iomix at cpu-load 100** (now in params.env,
      still PROPOSED until the freeze after the HAT-on pilot).
      stress-ng says "for stable load results, select a specific cpu stress method with
      --cpu-method other than 'all'": the default rotates methods, so the load (and bogo-ops/s,
      the RQ2 throughput figure) varies within a run. Pin one method (e.g. matrixprod) when
      freezing; also consider `--iomix` instead of the legacy `--io`.
      **Profile comparison** (2026-10-14, rt-v2, cooled, HAT removed, n = 1 each, 2 x 300 s,
      `pilot-profile-{allio,mxio,mxiomix}-cooled-1`; all `--cpu 4 --cpu-load 100 --vm 1
      --vm-bytes 256M`): all VALID, 0 lost, analyser 299,999 edges, flags 0x0, peak 61.2 /
      62.3 / 61.7 C. Tails identical within a few us (cyclictest p99.9 67 / 67 / 70 us, p99.99
      91 / 88 / 88 us; loop wake p99.9 71.4 / 72.2 / 73.7 us). Maxima differ: `all` + io
      cyclictest max 453 us, analyser jitter max 259 us, wake max 152.6 us; matrixprod + io
      112 / 134 / 114.7 us; matrixprod + iomix 124 / 120.5 / 103.9 us. Every `all` run so far
      had a large outlier (also 572 us in pilot-stress100-throttled-1); no matrixprod run
      exceeded 139 us (3 runs incl. pilot-mxiomix-throttled-1; corrected 2026-10-21 from "4").
      All four `all`-method runs: cyclictest max 432-603 us. Hypothesis, not shown: some
      rotated methods cause the stalls. matrixprod cpu bogo-ops/s (phase 1) 113.0 / 119.2.
      **Recommended for the freeze (user decision):** `--cpu 4 --cpu-load 100 --cpu-method
      matrixprod --vm 1 --vm-bytes 256M --iomix 1 --temp-path /var/tmp` (iomix does real file
      I/O on the NVMe, exercising the storage IRQ / block paths; legacy `--io` only calls
      sync()). Re-check on the HAT-on stack at the final pilot.
- [x] Logic analyser streams `PHASE_DURATION_S + LA_MARGIN_S` at `LA_SAMPLERATE` without drops
      (2026-10-10: 610 s at 4 MHz, constant input; exit 0, final VCD timestamp exactly 610.000 s,
      wall 610.1 s).
- [x] Live 1 kHz signal, 20 s, 4 MHz, software trigger D0=e (2026-10-11, rt-v2, GPIO27, idle Pi):
      edge count = loop cycles (19,999 after the trigger edge), no drops. Keep checking
      `la_edges` against `ros_cycles` in every run.
- [x] Analyser cross-checked against an independent clock (the loop's own CLOCK_MONOTONIC wake
      log) instead of hardware PWM: per-period |analyser - Pi| median 0.146 us, p99 0.70 us,
      max 2.7 us over 19,999 periods. Analyser crystal vs Pi clock: +98 ppm (+147 ppm in an
      earlier run) - estimate the ratio per run from the data; it does not affect jitter.
- [x] ROS 2 publish moved out of the RT thread (2026-10-11). Publishing from the SCHED_FIFO
      loop blocked it up to 8 ms (46/46 late episodes followed a >1 ms publish; 185 cycles
      >200 us late). With a lock-free hand-off to a normal-priority publisher thread: wake
      latency median 3.6 us, p99.9 7.0 us, max 7.6 us, 0 cycles >200 us; hand-off <= 8.1 us;
      0 hand-offs dropped. Middleware delay now shows in pub->sub latency (median 57 us,
      p99 6.5 ms, max 78 ms, 35/20000 lost) - an application-layer result, measured separately.
      (Functional test numbers from scratch files, idle Pi; not study data.)
- [x] GPIO chip label on the v2 kernels is `pinctrl-rp1` (gpiochip15 on rt-v2; found by label).
- [ ] Run length per run and battery minutes per run (energy block planning).
- [x] **FROZEN 2026-10-21** (git tag `params-frozen-2026-10-21`). Final decisions: stress profile
      matrixprod + iomix at cpu-load 100; throttled condition = firmware throttling at
      `temp_limit=70` (config.txt) with pre-heat to the first thermal flag and a reboot before
      every throttled run (campaign.py); GRACE_S=150 with capped, non-retried cool-down polls.
      Evidence: `pilot-hat-throttled-1` (default limit: no throttling, 79.85 C, 2,400 MHz),
      `pilot-templimit70-throttled-1` (limit 70: real throttling), `pilot-preheat-throttled-1`
      (both phases throttled, all layers complete), `pilot-hat-cooled-1` (cooled peak 64.45 C),
      `pilot-freezetest-1` (reboot step, temp_limit check, cooled-after-throttled: all VALID).
      Deployed to `/opt/rtstudy/harness` the same day (previous copy kept as a dated backup).

## Deviations after the freeze

`params.env` stays as frozen (its sha256 is unchanged). Each change below is to orchestration
only; runs record `harness_sha256`, so every run shows which harness version it used.

**D1 (2026-10-23): READY/go handshake before phase 1** (`run.sh` step 5, `campaign.py`).
- *Why.* In `campaign-preempt-cooled-b` run 8, three cool-down polls in a row timed out
  (00:41-00:43 IST, the first 3 minutes of the run). The fourth poll reached the Pi 30 s after the
  announced start, and the run was marked INVALID (`RULE1_VIOLATION`) as designed. Single failed
  polls in the first minutes of a run were seen before (night-2 chain log: `rt-cooled-a` run 9,
  `preempt-cooled-b` runs 1 and 3). The old design could not prevent this: it announced the start
  150 s ahead without knowing whether the laptop had heard it.
- *What the Pi journal shows (run 8).* eth0 stayed up (no link events). sshd accepted every failed
  poll and finished the session set-up in about 0.2 s. The session then hung until the laptop's
  20 s cap killed it (session closed exactly 20 s after it was accepted, no client disconnect).
  So the network did not drop; something stalled inside the login session after PAM set-up.
  **Cause not identified.** One unverified candidate: `pam_motd` runs the `/etc/update-motd.d`
  scripts on every ssh login. The Wi-Fi block (`rfkill`) at run start coincides in time but did
  not take Ethernet down. A timed-out poll leaves no session behind on the Pi.
  **Diagnosis 2026-10-24 (`data/raw/diag-ssh-stall-2026-10-24/`): not reproduced.** 46 logins
  around `rfkill block`/`unblock` took 0.41-1.07 s; every motd script ran in ≤ 103 ms as root in
  each Wi-Fi state; logins under the full study stress load took ≤ 2.29 s, and `landscape-sysinfo`
  (the one motd script that refreshes, when its cache is older than 1 min and load < 4) took
  ≤ 3.79 s under load and 0.59 s with a cold page cache. So rfkill, the motd scripts, load and a
  dropped page cache are each ruled out as a sufficient cause. One more stall was logged on
  2026-10-24 05:03:58 UTC (first login after a 24 min silent run): again the session was set up in
  0.2 s and then hung until the laptop's 60 s cap. The stall could still be on the laptop side
  (only seen during campaign runs, when the laptop has just captured and written a run's files);
  client-side `ssh -v` logs in campaign.py would show where it hangs. Low priority: with the
  handshake a stall only delays a run.
- *New protocol.* After cool-down (and pre-heat), `run.sh` writes READY into the manifest
  (`ready_wall_ns`, `phase1_earliest_wall_ns` = READY + `GRACE_S`, `go_deadline_wall_ns` = READY +
  600 s) and waits. On its next successful poll, `campaign.py` sends one idempotent go command. The
  command writes `/tmp/rtstudy-<run_id>.go` holding the phase-1 start, max(READY + `GRACE_S`, now +
  60 s), and prints it. From then on the laptop is silent until the computed end. `run.sh` never
  starts phase 1 without the go file. If the go command's answer is lost, it is repeated only
  while the repeat still ends before the earliest start it could have set. If no answer comes
  back, the laptop stays silent for the longest possible run and marks the analyser layer
  incomplete (`LA_INCOMPLETE`). New INVALID reasons: "no go from the laptop within 600s of READY"
  and "bad go file". New manifest keys: `go_seen_wall_ns` and `grace_actual_s`.
  `phase1_planned_wall_ns` now comes after the go.
- *Effect on the measurement.* None when polls work. The go then arrives within the first
  `GRACE_S` − 60 = 90 s after READY, and phase 1 starts at READY + 150 s, exactly as before. The
  interval gets longer only when three or more polls in a row fail; this is recorded in
  `grace_actual_s`. The start-temperature gate is unchanged. In cooled runs the extra time is
  idle at fan state 4; the cool-down wait before it already varies from run to run
  (`cooldown_wait_s`). In throttled runs the pre-heat load keeps running through the wait, as it
  did through the grace period. Its stress-ng `--timeout` (only a bound on a stray process) now
  includes the 600 s go deadline. Runs before D1 keep their old-protocol status; the old
  late-poll check is still in `campaign.py` for older run.sh copies. The `GRACE_S` comment in
  `params.env` still describes the old protocol; it stays as frozen (value and meaning as the
  minimum READY-to-phase-1 interval are unchanged).
- *Tests.* `harness/tests/test-step5.sh` (WSL: the real step-5 code against the real go command;
  normal, late go, idempotent repeat, timeout, too late, bad file, ended, not ready; 25 checks
  pass). `harness/tests/test_handshake.py` (laptop side, mocked Pi on a virtual clock; no contact
  inside a measurement for normal polls, the run-8 pattern, 5 failed polls, a lost go answer and
  an unconfirmed go; 8 scenarios pass). shellcheck clean.
- *Pilot* (`pilot-handshake-1`, 2026-10-23, preempt-v2, cooled, 2 x 60 s phases, test copy
  `/opt/rtstudy/harness-handshake`): both runs VALID. In each, the go came on the first poll
  (go seen 30.06 s after READY), `phase1_planned_wall_ns` = READY + 150 s exactly
  (`grace_actual_s=150`), and phase 1 began 2.04 s after it (the 2 s stress ramp). The go file
  was removed. 0 / 60,000 messages lost, analyser 59,999 edges, checksums OK.
- *Deployed* 2026-10-23 ~11:33 IST: `/opt/rtstudy/harness/run.sh` sha256 `e626aa8d…` (commit
  b0d0cc7); `params.env` unchanged (`873b77c5…`). Study runs from now on record
  `harness_sha256=cb00cf3d…`. The previous copy is kept as `/opt/rtstudy/harness.pre-handshake-20261023`.

**D2 (prepared 2026-10-29, deployed 2026-11-16, a8b1642): VBUS current in the watchdog, for the energy block.**
- *Why.* RQ2 energy is measured as system input power through the UPS HAT with the charger
  connected (user decision 2026-10-24), not battery-side over charge windows: same power path as the
  campaign, no battery cycling, no supervised charging per window. The campaign's watchdog logged VBUS
  voltage only, so that power could not be computed.
- *Change.* `watchdog.sh` reads 4 bytes of register 0x10 (VBUS mV and mA) instead of 2; the CSV
  gains a `vbus_mA` column after `vbus_mV`. `run.sh` reads only the first three columns by position,
  and the analysis reads columns by name, so nothing else changes. `analysis/rtstats.py` computes
  `sys_energy_J`, `sys_power_W_mean`, `sys_power_W_p1/p2` and `pack_power_share` when `vbus_mA` is
  present (VBUS power minus power into the pack); pre-D2 logs give the same fields as before.
  Checked: shellcheck clean; synthetic logs give the hand-computed powers; pre-D2 logs unchanged.
- *Status.* In the repo only. `/opt/rtstudy/harness` on the Pi still runs the campaign watchdog
  (study runs record `harness_sha256=cb00cf3d…`). Deploying D2 changes `harness_sha256`, so energy-block
  runs are identifiable; it needs the user's sudo OK, a pilot (`paper/energy-rule.md`, pilot gate)
  and an agreed energy rule. The campaign (all 120 runs) used the harness without D2.
- *Deployed* 2026-11-16 ~20:01 IST (user sudo OK in chat): `/opt/rtstudy/harness/watchdog.sh` sha256
  `f16e6b74…` (= repo, commit e992ff1); the other five files unchanged (`run.sh` `e626aa8d…`,
  `params.env` `873b77c5…`). Runs from now on record `harness_sha256=fde481e0…`. The previous copy
  is kept as `/opt/rtstudy/harness.pre-D2-20261116` (watchdog `dfcc59a6…`).

**Energy pilot (`pilot-energy-1`, 2026-11-16 20:08-21:24 IST, preempt-v2, cooled, 3 runs, analyser off,
charger in the HAT Type-C; room: ceiling fan on, AC off, window closed).** All 3 runs VALID with
`harness_sha256=fde481e0…`. Gates (`analysis/energy.py pilot pilot-energy-1` →
`data/derived/pilot-energy-1-energy-summary.md`): (1) VBUS current step 2 mA at ~840 mA = 0.24 % of
the reading (limit 1 %): PASS; (2) pack share ≤ 0.61 % per-run sample median, ≤ 0.78 %
`pack_power_share` (limit 5 %): PASS; (3) CV of `sys_power_W_mean` 0.18 % over 3 runs (limit 1.5 %):
PASS. System power ~12.8 W.

**Energy block orchestration (laptop side only, 2026-11-16, before any block data).** 30 single-run
specs `harness/blocks/energy-1-rNN-<kernel>.json` in the rotating order of `energy-1-order.txt`.
`chain.py --round-size 3` stops only at round boundaries: create `harness/STOP_AT_ROUND` (not
`harness/STOP`, which cuts a round), or pass `--stop-by HH:MM` (a round is started only if
`--round-minutes`, default 90, fits before it). Room state per session goes in
`data/raw/energy-1-sessions/room-log.csv`; `analysis/energy.py block` excludes a round whose
sessions disagree on the room state. Tested with mocked Pi calls (round stop, stop-by, no forwarding
of `--stop-by`, partial-round refusal) and `analysis/test_energy.py` (19/19).

**Energy block `energy-1`, session 1 (2026-11-16 21:52 → 2026-11-17 01:34 IST): stopped, not analysed.**
Round 1 complete, round 2 missing its voluntary run; the chain stopped when `uname -r` timed out
three times before `energy-1-r02-voluntary` (the Pi was up and idle when checked at 01:36; cause
not found). 3 of 8 runs INVALID with under-voltage (`r01-voluntary-001`, `r02-preempt-001`,
`r02-rt-001`), some at idle before phase 1. HAT input stayed steady (VBUS 15.02-15.10 V, pack
16.68 V, lowest cell 4,165 mV), so the drops are on the Pi's 5 V side, which the gauge does not see.
Room log: round 1 marked changed (the user played a game on the laptop ~21:00-23:00). Raw data kept
(c01a35a, dbe0061); see D3.

**D3 (2026-11-17, laptop side only, after the pilot-energy-1 and energy-1 data were seen): every
counted energy run must start with clear throttle flags, and the pilot gets a supply gate.**
- *Why.* `run.sh` counts only sticky bits newly set relative to `throttled_before`. A run that starts
  with sticky under-voltage (0x50000) already set can only show a new event if a 0.5 s watchdog sample
  catches it. All 3 `pilot-energy-1` runs and every retry in `energy-1` started that way, so the
  pilot's PASS never tested under-voltage. Idle 5 V after a reboot was 5.05-5.08 V
  (`data/raw/ups-hat/2026-11-17_5v-check-reboot/`): the drops are brief.
- *What.* A block spec with `"require_clear_flags": true` makes `campaign.py` read
  `vcgencmd get_throttled` before every run and reboot the Pi if any flag (bits 0-3, 16-19) is set;
  still set after the reboot → the block stops (exit 3). A VALID run whose `throttled_before` is not
  0x0 is marked `FLAGS_AT_START` (laptop-side marker, honoured by `derive.run_status`) and re-run.
  `analysis/energy.py`: a run is usable only with `throttled_before` 0x0, and pilot gate 4
  (supply) fails on any under-voltage flag or sample in any pilot run, VALID or not.
  `paper/energy-rule.md` "Amendment D3". The Pi-side harness is unchanged (`harness_sha256` stays
  `fde481e0…`).
- *Tests.* `harness/tests/test_clear_flags.py` (16/16, mocked Pi); `analysis/test_energy.py` (30/30).
- *Re-pilot `pilot-energy-3` (2026-11-18 22:27-23:43 IST, voluntary, D3, after the pogo realignment).*
  3/3 VALID, flags 0x0 before and after every run, no under-voltage sample: gate 4 PASS. But the
  watchdog logged no HAT gauge values in any run, and `i2cdetect -y 1` afterwards showed no device
  at all (0x2d absent, "Remote I/O error";
  `data/raw/ups-hat/2026-11-19_i2c-probe-after-pilot3/`). The realignment restored 5 V but not the
  gauge's I2C contact, so gates 1-3 FAIL for want of data (an instrument fault, not a measurement
  result). Every pre-flight must now also check that 0x2d answers.
- *Gauge not recovered; energy ended (2026-11-19, user decision).* A full HAT power cycle, a press
  test (0 of 358 probes answered) and a full disassembly and reassembly did not bring the gauge back
  at 0x2d; the 5 V supply stayed fine (5.13-5.19 V). Energy is reported as future work
  (`paper/energy-rule.md` "Outcome"). The campaign had no under-voltage
  (`data/derived/campaign-uv-check.txt`).
- *5 V logging (added 2026-11-18, laptop side).* `campaign.py` reads the Pi's 5 V input
  (`sudo -n vcgencmd pmic_read_adc EXT5V_V`, 10 samples ~0.1 s apart, one ssh call) before each run
  starts and after it has been pulled, never during the measured window, and writes
  `ext5v_before` / `ext5v_after` {min, median, max, n} to `block-log.jsonl` plus a log line. A failed
  read is logged, never fatal. Why: the pogo contact drifted (idle EXT5V 5.12 V on 11-15 → 4.89 V on
  11-18) before under-voltage showed; the per-run record shows such a drift early. First used from
  the launch after commit; `pilot-energy-3` (already running) does not have it. Tests 19/19.

**Energy re-pilot (`pilot-energy-2`, 2026-11-17 12:57-14:12 IST, rt-v2, cooled, 3 runs, D3 on, analyser
off; room: ceiling fan on, AC off, window closed).** 3/3 VALID, no reboot needed (flags 0x0 before
every run); every run `throttled_before` = `throttled_after` = 0x0, no under-voltage sample. Gates
(`data/derived/pilot-energy-2-energy-summary.md`): (1) step 0.234 % PASS; (2) pack share ≤ 0.451 %
sample median, ≤ 0.673 % `pack_power_share` PASS; (3) CV 0.329 % PASS; (4) supply PASS. System
power ~13.0 W. Block `energy-2`: 30 specs `harness/blocks/energy-2-rNN-<kernel>.json`
(`require_clear_flags`), order in `energy-2-order.txt` (same rotation as energy-1).

**Energy block `energy-2`, session 1 (2026-11-17 14:14-15:06 IST): stopped in round 1.** Both attempts
at `energy-2-r01-voluntary` started with flags 0x0 (the second after a D3 reboot) and both ended
INVALID with under-voltage (`throttled_after=0x50000`). Under-voltage-now samples fall in phase 1
and phase 2 under the study load (VBUS 500-970 mA at 15.03-15.07 V; HAT input steady), some with the
ARM clock capped at 1000 MHz. campaign.py stopped at its attempt limit (2). So under-voltage occurs
on clean starts too; per Amendment D3 the HAT 5 V output and its contact are checked before any
further energy run. Raw data af34af2.

**D4 (agreed 2026-11-19, `paper/energy-rule.md` "Deviation D4"): energy as PMIC rail power.** With the
HAT gauge gone, `watchdog.sh` also reads `vcgencmd pmic_read_adc` every sample (read-only) and writes
every ADC channel, in firmware order, to `pmic.csv` beside `watchdog.csv`. A failed read skips that
row and never ends the watchdog. `analysis/energy.py --source pmic` sums NAME_A × NAME_V over the
paired channels. Tests: `harness/tests/test-watchdog-pmic.sh` 7/7 (WSL, fake vcgencmd);
`analysis/test_energy.py` 45/45.
- *Deployed* 2026-11-19 ~16:05 IST (user sudo OK in chat, "Yes, deploy it"; Pi idle on rt-v2 after
  the iomix check): `/opt/rtstudy/harness/watchdog.sh` sha256 `cb07edb4…` (= repo, commit 745fbb7).
  The other five files are the same as the repo and unchanged (`run.sh` `e626aa8d…`, `params.env`
  `873b77c5…`). Runs from now on record `harness_sha256=dab65867…` (before: `fde481e0…`). Previous
  copy kept as `/opt/rtstudy/harness.pre-D4-20261119` (watchdog `f16e6b74…`).
- *Smoke test after deploy:* the deployed watchdog ran as root for 3 s (`timeout 3`, dummy unit name,
  output in /tmp, deleted afterwards). It wrote 6 rows to `pmic.csv`: 12 channels with both A and V
  (3V7_WL_SW, 3V3_SYS, 1V8_SYS, DDR_VDD2, DDR_VDDQ, 1V1_SYS, 0V8_SW, VDD_CORE, 3V3_DAC, 3V3_ADC,
  0V8_AON, HDMI), plus EXT5V_V (5.19-5.20 V) and BATT_V (0) without a current. Samples about 0.56 s
  apart at idle (`WATCHDOG_PERIOD_S=0.5`). The thermal zone was enabled before and after.
- *Pilot `pilot-energy-pmic-1` (2026-11-19 16:07-17:22 IST, rt-v2, cooled, 3 runs, D3 on, analyser
  off; room: ceiling fan on, AC off, window closed).* 3/3 VALID, flags 0x0 before and after every
  run, 5 V input 5.18-5.19 V around each run. Gates 1-4 PASS
  (`data/derived/pilot-energy-pmic-1-energy-summary.md`).
- *Unattended start of the block.* The user approved the block in chat before leaving ("Run the 13h
  energy block after the pilot is done"), on condition that the pilot passed. A laptop script
  (scratchpad `autostart-energy4.ps1`, log `data/raw/energy-4-sessions/autostart.log`) waited for
  the pilot's `campaign.py`, ran `energy.py pilot --source pmic`, and started
  `chain.py --round-size 3` with the 30 specs of `energy-4-order.txt` only on exit code 0. It also
  kept the laptop awake until the chain exited. It was tested dry on both paths before being armed.
  At 17:22 the gate check crashed (exit 1, a bug in `energy.py`'s HAT-only gate 3, fixed in a17c240),
  so the script correctly did not start the block. After the fix the check passed, and the same
  script started the chain at 17:25.
- *Block `energy-4` (2026-11-19 17:25 → 2026-11-20 06:20 IST).* 30/30 VALID at the first attempt;
  10/10 rounds; no reboot for flags. Three ssh calls timed out between runs (22:08, 05:01, 05:28)
  and succeeded on retry; none was inside a measured window. Room unchanged (room log; the user
  confirmed afterwards). Result: `data/derived/energy-4-energy-summary.md` and
  `paper/energy-rule.md` "Result under D4".

**D5 (prepared 2026-11-26, deployed 2026-11-26, 29480b7): the E2 kernel in `switch-kernel.sh`** (`paper/e2-patch-rule.md`).
`switch-kernel.sh` accepts `e2`. It selects K66 (`6.6.78-rt51-e2+`, built by `kernel/build-e2.sh` and
installed under `/boot/firmware/e2/` by `kernel/install-e2.sh`) by writing `os_prefix=e2/` before the
`kernel=` line. For `rt`, `preempt` and `voluntary` it removes any `os_prefix=` line and rewrites only
`kernel=`, exactly as before. `chain.py` knows the release. A dry test on a dummy `config.txt`
(scratchpad `e2switchtest.sh`) shows that e2 and back to rt gives a byte-identical file, and that e2
twice still gives one `os_prefix=` line; shellcheck is clean.
- Deploying it changes `harness_sha256` (which hashes `*.sh` and `params.env`). E2 compares only within
  E2, and both arms run under the same hash. `run.sh`, `watchdog.sh` and `params.env` are unchanged.

## Observations during the campaign

Not deviations: nothing in the protocol changed. Recorded so the analysis and the paper can
account for them.

**O1 (found 2026-10-24): the fan runs at one of two speeds at the same pinned fan state.**
Cooled runs pin `cooling_device0` at state 4, but over the measured phases the fan sits either at
about **8,200-8,300 RPM** or at about **8,800-8,850 RPM** (watchdog `fan_rpm`, 0.5 s polls). It
holds one level for most or all of a run and sometimes switches part-way through. Numbers from
`analysis/fan_levels.py` → `data/derived/fan-levels.csv`: per run, the median RPM, the share of
samples ≥ 8,500 RPM (the gap between the levels; split chosen after seeing the logs), and SoC
temperature, all over phase 1 start to phase 2 end. "High" below means a share ≥ 50 %.

| Block | High-level runs: run, status, median RPM, share ≥ 8,500, median SoC °C | Other VALID runs: median RPM, median SoC °C |
|---|---|---|
| baseline-rt-cooled-1 (24 runs) | none | 20 runs: 8,289-8,342; 57.9-60.6 |
| preempt-cooled-a | #2 VALID 8,844, 90 %, 57.3 | 9 runs: 8,262-8,303; 57.3-58.4 |
| preempt-cooled-b | #6 VALID 8,839, 100 %, 56.2; #7 VALID 8,844, 91 %, 56.8; #8 INVALID (rule 1) 8,839, 100 %, 57.9 | 8 runs: 8,053-8,257; 57.3-60.6 |
| rt-cooled-a | #10 VALID 8,846, 71 %, 57.3 | 9 runs: 8,190-8,271; 58.4-59.5 |
| rt-cooled-b | #4 VALID 8,815, 100 %, 56.8; #7 VALID 8,815, 95 %, 56.8; #8 VALID 8,769, 63 %, 57.3 | 7 runs: 8,176-8,221; 57.3-58.4 |
| voluntary-cooled-a | #10 INVALID (throttle flag, room AC off) 8,865, 80 %, 57.3 | 10 runs: 8,274-8,324; 57.9-59.0 |
| voluntary-cooled-b | #5 VALID 8,862, 100 %, 55.6 | 9 runs: 8,205-8,259; 56.2-57.3 |

- **It is a real speed change, not a tachometer misread.** Within a block, high-level runs have
  the lowest or near-lowest median SoC temperature (about 0.5-1.5 °C below the block's other runs,
  for example rt-cooled-b 56.8 °C against 57.3-58.4 °C).
- **Not caused by the power supply.** The HAT readings were flat in every Night 3 run (VBUS about
  15.05 V, pack 16.68 V, 0 mA), at both levels.
- **Cause not identified.** The baseline (2026-10-21/22, 24 runs) never reached the high level; it
  first appears in campaign-preempt-cooled-a run 2 (Night 1). One coincidence, not an
  explanation: voluntary-cooled-a run 10 (high level) is the run in which the room AC had been
  switched off and the SoC reached 71 °C.
- **VALID cooled runs at the high level, per kernel:** PREEMPT 3 of 20, RT 4 of 20, VOLUNTARY 1 of
  20. So cooling was not perfectly constant across cooled runs, and not identically distributed
  across kernels. Report it as a limitation; per-run `fan_rpm_median` (also in `runs.csv`) can be
  used as a covariate. It does not change validity: every listed VALID run met the cooled-condition
  checks (no throttle flags, ARM clock 2,400 MHz).
- Throttled runs have the fan stopped (state 0) and are not affected.
- **When it happens (watchdog logs).** Every run starts at the low level. In 10 runs the fan jumped
  to the high level and stayed there, to the end of the run in 9 of them (preempt-cooled-a run 2
  went back down after 951 s). The jump came at -111, -99, -2, 7, 7, 55, 69, 136, 339 and 436 s
  relative to the start of phase 1, so half of them within about 70 s of phase 1. In 3 more runs
  (rt-cooled-a run 3, rt-cooled-b runs 5 and 10) it went up for only 11-24 s. The next run starts
  low again: each run re-writes state 4 after the governor has moved the fan between runs.
- **Test on the idle Pi** (2026-10-24, `data/raw/diag-fan-levels-2026-10-24/`, 28 min: idle, study
  stress, idle, four state 3 → 4 re-applications): no sustained high level (one ~5 s excursion).
  The PWM duty `pwm1` was 250 at state 4 (175 at state 3) in every sample, so the kernel did not
  drive the fan differently. The 5 V rail fell from 5.107 V (idle median) to 4.937 V under stress,
  and the fan slowed slightly (8,196 → 8,169 RPM), so a supply change does not explain the jump.
  The campaign rate (10 sustained episodes in about 89 runs x ~25 min at state 4, roughly one per
  3-4 h) made a 28 min test unlikely to catch one.
- **The speed at state 4 also drifts over days:** 7,719 RPM idle on 2026-10-11
  (`data/raw/fan-calibration/`), 8,196 RPM idle on 2026-10-24 (test above), same setting.
- **Reading:** with the duty constant and the supply ruled out, the level changes most likely come
  from the fan's own motor electronics. Unproven; no further test is planned during the campaign.

## Campaign schedule (agreed 2026-10-21, run 2026-10-21 to 2026-10-26; each chain approved in chat before it ran)

Blocks: `harness/blocks/campaign-{rt,preempt,voluntary}-{cooled,throttled}-{a,b}.json`, 10 valid runs
each (20 per kernel x condition). Halves of the same cell run on different days and in different
positions, so ambient drift does not line up with one kernel. Run with `harness/chain.py`, which
switches the kernel between blocks (switch-kernel.sh, reboot) and stops at the first block that
does not complete. Estimated: cooled ~27 min/run (~4.5 h per half), throttled ~30 min/run
(reboot + pre-heat; ~5 h per half).

Gate before any of this: the baseline (`baseline-rt-cooled-1`, 20 cooled RT runs, started
2026-10-21 20:18) and `analysis/baseline.py`; pass/fail criteria from the pre-registered analysis plan.

| Session | Chain (in order) | Attended |
|---|---|---|
| Night 1 | preempt-cooled-a -> voluntary-cooled-a | no |
| Night 2 | rt-cooled-a -> preempt-cooled-b | no |
| Night 3 | voluntary-cooled-b -> rt-cooled-b | no |
| Day 1 | voluntary-throttled-a -> rt-throttled-a | yes |
| Day 2 | preempt-throttled-a -> voluntary-throttled-b | yes |
| Day 3 | rt-throttled-b -> preempt-throttled-b | yes |

A day can be split into two ~5 h sessions (one block each). Ambient temperature is not logged by
any sensor; note the room temperature per session in the block's ambient_c if a thermometer is at hand.
