# E5a: a tuned best case, CPU isolation on the RT kernel (rule)

Status: **AGREED 2026-12-02 ~07:15 IST.** The user chose in chat:
- "Partial tuning";
- "ABBA, 10 per arm";
- "CPU 3's p99.99";
- "Agree and approve sudo", which approves the listed sudo steps for an unattended run.

**Done 2026-12-02 (main block 11:10-19:38 IST; run record below).** **Amendment 1, 2026-12-02 ~08:00 IST, before any counted run** (agreed in chat: "Go ahead with
this plan"; see the section below). Arm B's cyclictest is started under `taskset -c 0-3`.

Written the same morning, after E4 and before any E5a data. Part of the journal extension
(`paper/journal-extension-plan.md`, E5a). It changes no campaign result. Points marked **(choice)**
were the user's decisions.

## Question

How far is the out-of-the-box PREEMPT_RT kernel used in this study from a tuned setup in which
the control loop has a CPU to itself? This lets the study's numbers sit next to tuned setups in
earlier work (Giacomossi et al. [1]) without pretending the campaign was tuned.

## Kernel and condition

- **Kernel:** `6.12.105-rt-v2+`, the campaign's RT kernel, unchanged.
- **Condition:** the campaign's cooled condition, with the frozen load, phases and validity checks.
  The firmware limit is 70 °C, restored and checked after E4.

## What is tuned (choice)

- **Isolation:** CPU 3 is isolated with `isolcpus=domain,managed_irq,3 irqaffinity=0-2` on the
  kernel command line.
  - The scheduler then places no unpinned task on CPU 3.
  - Managed interrupts, and every interrupt whose affinity can be set, go to CPUs 0-2.
- **Pinning:** the ROS 2 loop's real-time thread is pinned to CPU 3 (`LOOP_CPU=3`; the loop node
  pins only its own thread). The middleware threads, the sink and stress-ng are unpinned, so they
  run on CPUs 0-2.
- **What is not tuned, and why:** `nohz_full` and `rcu_nocbs` are not used. This kernel was built
  without `CONFIG_NO_HZ_FULL` and `CONFIG_RCU_NOCB_CPU` (`kernel/rt/v2/config-6.12.105-rt-v2+`),
  so they would have no effect. Rebuilding would make a different kernel from the one the
  campaign measured. The paper says that E5a is a partial tuning: isolation and IRQ affinity, not
  tickless operation.

## Arms and design (choice)

- **A (reference):** the default command line and `LOOP_CPU=""`, as in the campaign. That is the
  frozen `params.env` and the deployed harness.
- **B (tuned):** the isolation above and `LOOP_CPU=3`. It runs from a params file
  `harness/params-e5a.env`, a byte copy of `params.env` with only `LOOP_CPU` changed, and a Pi
  folder `/opt/rtstudy/harness-e5a`. As in E4, the folder is a byte copy of the deployed harness
  with only `params.env` replaced.
- **Order:** ABBA in sub-blocks of 5, 10 VALID runs per arm, about 8.5 h. A reference arm in the
  same session keeps the comparison within E5a. Comparisons with the campaign and with E2's K612
  runs are descriptive.
- **Switching:** the command line changes only between sub-blocks, through
  `harness/e5a/set-isolation.sh on|off`. That script keeps a backup of `cmdline.txt` and adds or
  removes exactly the isolation tokens. A reboot follows, and `/proc/cmdline` is checked before
  the next run.
- **Unattended:** cooled runs may run unattended (master plan). The user is not needed during the
  block.

## Gates

1. **Setup.** The harness change passes its tests. After `set-isolation.sh on` and a reboot,
   `/proc/cmdline` contains the isolation tokens. After `off` and a reboot, it contains none.
2. **Pilot (not counted).** One run per arm, B first.
   - Both runs must be VALID, with a complete analyser capture.
   - B's manifest `cmdline` must contain the tokens.
   - B's `ros2-loop.log` must show no affinity error.

   If the pilot fails, E5a stops and the result is reported.
3. **Every counted run** is checked by the analysis against its own manifest. Arm A's `cmdline`
   must contain no `isolcpus`. Arm B's must contain the tokens, and its block must say `LOOP_CPU=3`.
   A mismatch is reported, and the run is not counted.

## Analysis rule (fixed now; choice on the kernel-layer metric)

- **Metrics:**
  - **Kernel layer: cyclictest p99.99 on CPU 3,** the isolated CPU in B and the same CPU in A.
    It is read from that CPU's column of the cyclictest histogram. The campaign's pooled
    p99.99 (all four CPUs) is reported descriptively. In B the other three CPUs carry the whole
    load, so a pooled figure would mix the tuned CPU with the busier ones.
  - **Application and hardware layers:** ROS 2 wake p99.9 and analyser jitter p99.9, as in the
    campaign. In B both measure the loop on the isolated CPU.
- **Decision (`paper/analysis-rule.md` rule 2, unchanged):** A and B differ on a metric only if
  the seeded bootstrap 95 % CIs of their medians do not overlap **and** the medians differ by at
  least the campaign's thresholds: 8.70, 7.31 and 8.70 µs, which are 10 % of the RT-cooled
  baseline medians.

**Interpretation.** These statements are fixed before the data, and only the matching one is
reported:
- **B lower on all three metrics:** on this board, giving the loop an isolated CPU shortens its
  tails at every layer, by the stated amounts. Out of the box is measurably short of the tuned
  case.
- **No detectable difference on all three:** on this board, the out-of-the-box RT kernel's tails
  are within the study's smallest difference of interest of this tuned setup.
- **Any other pattern:** report each metric's outcome, its direction and its size against the
  threshold, without a general statement.
- **Always:** with 10 runs per arm, the intervals are wider than the campaign's 20-run intervals.

**Descriptive measures.**
- Pooled cyclictest p99.99 and maximum, and per-CPU maxima.
- Maxima and CCDFs of all three layers.
- stress-ng throughput per stressor, with rule 2 as in RQ2. B is expected to lose throughput,
  because the load runs on three CPUs.
- Message loss, peak temperature, and how A and B compare with the campaign's RT-cooled runs and
  E2's K612 cooled runs.

The analysis script is written and tested on synthetic data before the first counted E5a run, and
committed with this rule.

## Sudo on the Pi (asked at the time)

- installing `/opt/rtstudy/harness-e5a` and `set-isolation.sh`;
- `set-isolation.sh on` and `off`, each with a reboot, at the pilot and at each arm change;
- `off` once more at the end;
- the campaign's own `sudo -n` calls.

## Limits

One board, one kernel, and a partial tuning (no tickless operation, no RCU offload). One isolated
CPU, with the load squeezed onto the other three. 10 runs per arm. Cooled only.

## Amendment 1 (2026-12-02, before any counted run)

**Problem found by the pilot.** The tuned pilot run (`pilot-e5a-b-1`) was VALID, but its
cyclictest histogram had 3 columns, not 4. Under `isolcpus`, `cyclictest -S` starts one thread
per CPU in its default affinity, and the isolated CPU 3 is not in it. So the kernel-layer metric
above, cyclictest p99.99 on CPU 3, could not be computed for any tuned run. Gate 2 did not check
this.

**Change.** In `/opt/rtstudy/harness-e5a/run.sh` only, cyclictest is started as
`taskset -c 0-3 cyclictest -m -S ...`. The wider affinity lets `-S` start one thread per CPU,
CPU 3 included. All cyclictest arguments are unchanged. Without isolation the prefix changes
nothing, so arm A keeps the deployed harness, as before. `harness-e5a` is now the deployed
harness with `params.env` replaced and this one line of `run.sh` changed; `install-e5a.sh`
checks both. Phase 1 (cyclictest) and phase 2 (the ROS 2 loop) are separate, so the cyclictest
thread on CPU 3 does not share the CPU with the loop.

**Gate 2, added check.** Both pilot runs must have a cyclictest histogram column for every CPU
(4). `e5a_sequence.py` checks this for every pilot run.

**Pilot.** The tuned pilot is re-run as `pilot-e5a-b-2` with the corrected folder. The reference
pilot (`pilot-e5a-a-1`) stands, because arm A did not change. `pilot-e5a-b-1` is kept in
`data/raw` and reported as a pilot, never counted.

Everything else in the rule is unchanged: arms, order, metrics, thresholds, interpretation.

## Run record (not part of the rule)

- **2026-12-02 ~07:20 IST, setup.** Pi on `6.12.105-rt-v2+`, no isolation tokens,
  `temp_limit=70`, 43.9 °C, throttle flags clear, 5 V input 5.19 V. Harness, analysis and tests
  committed (`0b5b102`). `harness-e5a` and `set-isolation.sh` installed with the approved sudo.
  Laptop on mains. Analyser seen by sigrok. The UPS HAT did not answer on I2C (0x2D); reported
  to the user, not touched.
- **07:23 IST.** Runner started (pilot, then main). Isolation on after one reboot; `/proc/cmdline`
  confirmed.
- **`pilot-e5a-b-1` (tuned), 07:24-07:49 IST: VALID.** cyclictest had 3 columns (CPU 3 not
  measured), which led to amendment 1. Descriptive pilot values (from `derive.summarise_run`):
  cyclictest p99.99 72 µs over CPUs 0-2, per-CPU maxima 218, 183, 242 µs; ROS 2 wake p99.9
  28.419 µs; analyser jitter p99.9 41.5 µs; 0 messages lost; 58.95 °C peak. Throughput,
  phase 1 / phase 2 (bogo-ops/s): cpu 90.86 / 60.01, vm 21,708.12 / 14,346.68, iomix
  1,012.05 / 406.81. No affinity error in the loop log.
- **07:49 IST.** Isolation off after one reboot; `/proc/cmdline` confirmed. Reference pilot
  `pilot-e5a-a-1` started 07:50 IST. The gate check for CPU columns was added to
  `e5a_sequence.py` during this run, so the runner's `main` step refuses after the pilot.
- **`pilot-e5a-a-1` (reference), attempt 1, 07:50-08:38 IST: INVALID,** throttle flags in a
  cooled run (`0xe000e`). Peak 71.05 °C with the fan at 8,828 rpm; first throttle 190 s into
  the run; the wait for the 45 °C start temperature took 1,430 s. Earlier cooled runs (60 VALID):
  peak median 62-63 °C, highest 64.45 °C, start wait at most 100 s.
- **Attempt 2, 08:38-09:08 IST: INVALID,** start temperature (45 °C) not reached in 1,800 s.
  The block stopped on its budget (2 attempts). The command line was confirmed at the default.
  Raw data committed (`d27987a`).
- **Cause (user, ~09:00 IST):** the room fan was off. At 09:10 IST the idle Pi read 52.7 °C
  (07:20: 43.9 °C). **E5a paused at the user's request.** The corrected `harness-e5a`
  (amendment 1) is not yet installed on the Pi.
- **Resume, ~10:15 IST.** User: "Fan on, resume". The UPS HAT is seated but silent on I2C, a
  known deviation from an earlier session. The old `harness-e5a` was renamed
  `harness-e5a.pre-amend1-20261202` and the corrected folder installed (approved sudo; `run.sh`
  differs from the deployed one only in the `taskset` line). At 10:19 IST the idle Pi read
  43.9 °C with its fan stopped, and the runner was relaunched.
- **Pilot after amendment 1.** `pilot-e5a-b-2` (tuned), 10:20-10:45 IST: VALID, 4 cyclictest
  columns, CPU 3 p99.99 51 µs. `pilot-e5a-a-1` attempt 3 (reference), 10:45-11:10 IST: VALID,
  60.6 °C peak. **Gate: PASS** (`data/derived/e5a-pilot-gate.md`; data `12f27ec`).
- **Main block, 11:10-19:38 IST: 20 VALID runs in 20 attempts.** `e5a-a-1` 5/5 (`6fdc70b`),
  `e5a-b-1` 5/5 (`d1123eb`), `e5a-b-2` 5/5 (`5556d97`), `e5a-a-2` 5/5 (`88e4797`). Every
  arm change was followed by a reboot and a `/proc/cmdline` check, and the command line was
  restored to the default at the end. No run lost a message or set a throttle flag. Reference
  runs peaked at 61.15-62.25 °C, tuned runs at 57.85 °C.
- **Analysis** (`analysis/e5a_compare.py`, `1babb04`): tuned (B) lower on all three primary
  metrics, the rule's fixed statement for that outcome. CPU 3 cyclictest p99.99 85.50 → 42.50 µs,
  ROS 2 wake p99.9 73.56 → 29.23 µs, analyser jitter p99.9 87.50 → 42.00 µs. The CIs are
  disjoint. Maxima are not lower (descriptive). Write-up: `paper/results.md`, `paper/method.md`
  section 13, `paper/discussion.md` 5.7.
