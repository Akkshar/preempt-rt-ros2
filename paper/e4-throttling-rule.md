# E4: deeper throttling (rule)

Status: **AGREED 2026-11-29 ~23:13 IST.** The user wrote "Agree" in chat to the draft and its five
choices (clock gate at 2,000 MHz, lowest passing limit, RT-only pilot, ABC CBA order, no 70 C
reference arm). Written the same evening during the E2 throttled block, before any E4 data
existed. Part of the journal extension (`paper/journal-extension-plan.md`, E4; sequence in
`paper/experiment-sequence.md`). It changes no campaign result. Points marked **(choice)** were
the user's decisions.

## Question

The campaign's throttled condition lowered the ARM clock by only about 7-9 % (2,400 to
2,185-2,240 MHz median, `temp_limit=70`, fan stopped). Does the RQ1 ranking of the three kernels
still hold when the firmware throttles clearly harder?

A lower limit throttles harder, but at a lower SoC temperature. So E4 also separates the effect of
clock reduction from the effect of heat. The paper says so.

## Kernels

The campaign's three v2 kernels, unchanged: `6.12.105-rt-v2+` (RT), `6.12.105-preempt-v2+`
(PREEMPT) and `6.12.105-voluntary-v2+` (VOLUNTARY). K66 (E2) is not part of E4.

## Condition

- The campaign's throttled condition, except for the firmware limit: fan stopped, thermal zone
  disabled (re-enabled on every exit path), pre-heat to the first thermal flag, a reboot before
  each run, the same load, the same 2 x 600 s phases, logic analyser on, 85 C abort.
- **Firmware limit:** `temp_limit` in `/boot/firmware/config.txt`, set to a candidate below 70 C.
  Candidates: **65 and 60 C**. `switch-kernel.sh` rewrites only the `kernel=` and `os_prefix=`
  lines, so a kernel switch keeps the limit. `run.sh` already marks a run INVALID if the firmware
  reports a limit other than the params file's `TEMP_LIMIT_C`.
- **No cooled run while a limit below 70 is set.** Cooled runs peak near 64 C, so they would
  throttle. After E4 the limit goes back to 70, and `vcgencmd get_config temp_limit` must report 70
  before any cooled run (E5a included).

## Harness change (a deviation, committed and tested before any E4 data)

`harness/params.env` stays frozen and untouched. E4 needs:

1. **One params file per limit**, `harness/params-e4-<limit>.env`: a byte copy of `params.env`
   with only `TEMP_LIMIT_C` changed (and a header line saying so). A diff against `params.env`
   is kept with the rule.
2. **One Pi harness folder per limit**, `/opt/rtstudy/harness-e4-<limit>/`: the deployed scripts,
   byte-identical (sha256 checked), plus that params file as `params.env`. Each run then records
   its own `params_sha256` and `harness_sha256`. `switch-kernel.sh` keeps running from
   `/opt/rtstudy/harness` (chain.py's path is unchanged).
3. **campaign.py** accepts a non-default `--harness` for `e4-*` blocks (today only `pilot-*`), and
   **chain.py** forwards `--harness` and `--params`. Laptop tests cover the new path.
4. **`harness/set-temp-limit.sh <value>`** (sudo, asked at the time): keeps a dated backup of
   `config.txt` outside the harness folder, sets exactly one `temp_limit=` line, and prints it.
   The value takes effect at the next boot, so it is checked after the reboot with
   `vcgencmd get_config temp_limit`.

## Gates

1. **Setup.** The harness change passes its tests. After `set-temp-limit.sh` and a reboot, the
   firmware reports the candidate limit.
2. **Pilot (not counted).** On the RT kernel: 2 throttled runs at 65 C, then 2 at 60 C. Each run
   must be VALID by the campaign's own checks, with a complete analyser capture.
   - **Clock gate (choice):** a limit passes if, in both of its pilot runs, the median ARM clock
     over the last 120 s is **at most 2,000 MHz**. That is about 8.5 % below the 70 C condition's
     lowest median (2,185 MHz) and below every median seen at 70 C, including the 2,130 MHz runs
     in E2. The plan said "clearly below" without a number, so this number is a proposal.
   - **Choice of limit (choice):** the main block uses **the lowest candidate that passes**: 60
     if it passes, otherwise 65. If neither passes, E4 stops. The pilot data are then reported
     descriptively as "this firmware does not throttle clearly deeper at these limits on this
     stack". The plan names a clock floor near 1,500 MHz as the risk.
   - Possible reasons to stop the pilot: an 85 C abort (not expected at a lower limit), a Pi that
     does not come back, or a limit the firmware does not report.

## Design (main block)

- **Runs:** 10 VALID throttled runs per kernel, 30 in total, in sub-blocks of 5. The same
  validity checks and re-runs as the campaign apply.
- **Order (choice):** ABC CBA, with A = RT, B = PREEMPT, C = VOLUNTARY. Night 1 runs A, B, C (15
  runs, about 7.5 h). Night 2 runs C, B, A (about 7.5 h). Each night is attended from start to end.
- **Kernel switching:** only between sub-blocks (`chain.py`), never during a run.
- **Room:** recorded at each sub-block start. Ambient matters more here: at a lower limit the
  firmware's clock depends on how fast heat leaves the stack.
- **Reference arm (choice):** none at 70 C inside E4, because a mid-block limit change would need
  an extra config edit and reboot with sudo for every switch. The shift from 70 C to the deeper
  limit is therefore **descriptive**. Within kernels it is compared with the October campaign's
  throttled runs (time-separated). For RT it is also compared with E2's K612 throttled runs from
  2026-11-29, which use the same kernel and were run a few days before E4.

## Analysis rule (fixed now)

The metrics and decision rule are those of `paper/analysis-rule.md`, unchanged:
- **Metrics:** cyclictest p99.99, ROS 2 wake p99.9 and analyser jitter p99.9, per run.
- **Decision:** two kernels differ on a metric only if the seeded bootstrap 95 % CIs of their
  medians (10,000 resamples) do not overlap **and** the medians differ by at least the campaign's
  thresholds (8.70 µs, 7.31 µs and 8.70 µs; 10 % of the RT-cooled baseline medians).

**Primary question.** Rank the three kernels pairwise at the E4 limit (3 pairs x 3 metrics = 9
outcomes). "The ranking holds at deeper throttling" if all 9 outcomes match the campaign's cooled
RQ1 outcomes.

**Interpretation.** These statements are fixed before the data, and only the matching one is
reported:
- **All 9 match:** the kernel ranking holds when the firmware throttles to about <median clock>
  MHz at a <limit> C limit.
- **Any differ:** report which pair and metric changed, in which direction, and by how much
  against its threshold. Say whether the same pair and metric was already a threshold-edge case
  at 70 C (results.md, RQ3).
- **Always:** with 10 runs per kernel, the intervals are wider than the campaign's 20-run
  intervals, and the paper says so.

**Descriptive measures.** Maxima and CCDFs. The shift of each primary metric from 70 C to the E4
limit per kernel (descriptive; see the reference arm above). A per-run plot of each primary
metric against the median ARM clock over the last 120 s, with the campaign's 70 C runs and E4's
runs, which separates clock from heat as far as two limits allow. Thermal measures: peak SoC
temperature, time to first throttle, median and minimum clock. stress-ng throughput per stressor
with rule 2, as in RQ2. ROS 2 message loss.

The analysis script is written and tested on synthetic data before the first counted E4 run, and
committed with this rule.

## Sudo on the Pi (asked at the time, not now)

Deploying the per-limit harness folders, `set-temp-limit.sh` (65, 60, the chosen limit, and back
to 70), the reboots that follow, and the `switch-kernel.sh` calls chain.py makes between
sub-blocks.

## Limits

One board, one firmware, and two candidate limits. A lower limit changes both clock and
temperature, so clock and heat are not fully separated. 10 runs per kernel. The deeper condition
is a firmware setting, not a natural thermal environment. Exploratory with respect to the
campaign: a new session, weeks later.

## Run record (not part of the rule)

- **Harness change built and tested** (2026-11-29 23:24 to 2026-11-30 00:12, in a scratch copy, so
  the running E2 chain never loaded changed code). Merged into the repo on 2026-11-30 at 05:31,
  after the E2 throttled chain and its sequencer had exited. It was committed with this note
  before any E4 data.
  - `harness/campaign.py`: `e4_refusal()`, which allows a non-default `--harness` only for
    `pilot-*` and `e4-*` blocks, and makes a block's `temp_limit_c`, its params file and its
    `/opt/rtstudy/harness-e4-<limit>` folder agree. `harness/chain.py` forwards `--harness` and
    `--params`.
  - `harness/params-e4-65.env` and `params-e4-60.env`: `params.env` plus an "# E4 " header line,
    with only `TEMP_LIMIT_C` changed.
  - `harness/e4/set-temp-limit.sh` and `harness/e4/install-e4.sh`. The rule named
    `harness/set-temp-limit.sh`. The scripts sit in `harness/e4/` and are deployed outside every
    Pi harness folder (`/opt/rtstudy/set-temp-limit.sh`), so no folder's `harness_sha256`
    changes.
  - Block files: `pilot-e4-{65,60}-rt-1`, `e4-{65,60}-{rt,preempt,voluntary}-{1,2}` and
    `e4-{65,60}-night{1,2}-order.txt`.
  - Analysis: `analysis/e4_compare.py`, with `analysis/test_e4_compare.py` (23/23 on synthetic
    data). `analysis/rtstats.py` gains `arm_mhz_meas_min`, the measured-phase minimum ARM clock
    the rule asks for. `analysis/derive.py` gains `--out`.
  - Tests in the repo at merge: `test_e4.py` 0 failures, `test-e4-scripts.sh` 0 failures,
    `test_clear_flags.py` 0 failures, `test_handshake.py` as before (its one "EXPECTED" line).
    `test_e2_compare.py`, `test_e4_compare.py`, `test_iomix_check.py`, `test_x86_compare.py` and
    `test_energy.py` all have 0 failures.
  - Corrected the same day, before any E4 data: `e4_compare.py`'s baseline check compared the
    baseline median with the threshold values (the bug found when `e2_compare.py` first ran on
    real data; see the E2 run record). The test now uses real magnitudes: 24/24.
- **Pi folders installed** (2026-11-30 13:13-13:14 IST, after E2 had ended, with the Pi idle on
  K66). The user's general sudo approval was given in chat on 2026-11-30 at about 01:47 ("do you
  need sudo permissions for anything, if so take my approval now"), and was used only for this
  install. The files were staged in `~/e4-stage` (kept there).
  - `sudo -n bash ~/e4-stage/install-e4.sh 65 …` and `… 60 …` each reported "all files except
    params.env byte-identical to /opt/rtstudy/harness".
  - `harness-e4-65`: `params_sha256` `d189644e…`, `harness_sha256` `4ccf2f7b…`.
  - `harness-e4-60`: `params_sha256` `4af13744…`, `harness_sha256` `21c3596b…`.
  - `/opt/rtstudy/set-temp-limit.sh` (root, 755): sha256 `99d7fb4a…`, the repo's file.
  - **Not changed:** `/opt/rtstudy/harness` (its `params.env` is still `873b77c5…`) and the
    firmware limit (`vcgencmd get_config temp_limit` = 70; `config.txt` line 67
    `temp_limit=70`). Setting a lower limit belongs to the attended pilot.
- **Sequencer** (2026-11-30, before any E4 data): `harness/e4_sequence.py` with subcommands
  `pilot`, `night 1|2`, `restore` and `gate`. It runs the rule's steps in order and applies the
  gate as `gate_decision()`: 2 VALID runs per limit, each at most 2,000 MHz, then the lowest
  passing limit. Its test, `harness/tests/test_e4_sequence.py`, passes 8/8. Each subcommand is
  still approved in chat before it starts.
- **Pilot and night 1** (2026-12-01, attended; the user was present and awake throughout).
  - **Approval:** "start it now, I'm here" (about 14:14 IST) covered the pilot and its sudo calls
    (`switch-kernel.sh rt`, `set-temp-limit.sh 65` and `60`, each with a reboot, and the
    campaign's own `sudo -n` calls). "Yes, start after pilot" approved night 1 before the pilot,
    conditional on the gate passing.
  - **Room:** fan on, AC off, window closed at the pilot start. For the PREEMPT and VOLUNTARY
    sub-blocks the user answered "unchanged" at each start.
  - **Pre-flight (14:14):** sigrok saw the analyser, the Seagate was unplugged, Ethernet was up,
    the laptop was on mains, and the Pi was on K66 at `temp_limit=70`, 45.5 °C.
  - **Runner:** a laptop-side runner (scratch `e4_tonight.py`) ran `e4_sequence.py pilot`, then
    `night 1`. It held the laptop awake with SetThreadExecutionState, and the app held it awake too.
  - **Pilot** (14:15-16:05). The switch to RT and each limit change worked. After each reboot,
    the firmware reported the new limit. All 4 runs were VALID with complete captures.
    - 65 °C: last-120 s median ARM clock 1,500 and **2,125 MHz**, peak 67.75 °C.
    - 60 °C: 1,500 and 1,500 MHz, peak 63.35 °C.
    - **Gate:** 65 °C fails and 60 °C passes, so the main block runs at **60 °C**
      (`data/derived/e4-pilot-gate.md`). Pilot data and gate are in `a55e35a`; the pilot runs
      are not counted.
  - **Night 1 at 60 °C** (16:05-23:13). RT 5 VALID in 5 attempts (`8fe836e`), PREEMPT 5 VALID in
    6 (`4219f6a`), VOLUNTARY 5 VALID in 5 (`f62630c`).
    - The one INVALID run (PREEMPT run 5) was an analyser capture that stopped at about 309 s.
      The analyser was still visible afterwards, and the harness re-ran the run.
    - Every VALID run had a last-120 s median ARM clock of 1,500 MHz, a peak of 63.35-64.45 °C,
      0 ROS 2 messages lost and a complete capture.
    - Kernel switches took under a minute. `temp_limit` stayed at 60 throughout and is left at 60
      for night 2; no cooled run happens in between.
- **Night 2 at 60 °C** (2026-12-01 23:17 to 2026-12-02 06:20, attended).
  - **Approval:** "Right now" (about 23:15), and "Yes, restore after" approved the sudo restore to
    70 if night 2 completed cleanly.
  - **Room:** "Unchanged" at the start and at the PREEMPT switch. For RT, the user said in advance
    that the room would stay unchanged.
  - **Runner:** a second runner (scratch `e4_night2.py`) ran `e4_sequence.py night 2`, then
    `restore`.
  - **Runs:** VOLUNTARY 5 VALID in 6 attempts (`bd4a07f`), PREEMPT 5 VALID in 5 (`f756c6c`), RT
    5 VALID in 5 (`14ef216`).
    - The one INVALID run (VOLUNTARY run 3) was an analyser capture that stopped at about 333 s.
      The analyser was still visible, and the harness re-ran the run.
    - Every VALID run had a 1,500 MHz clock, a peak of 62.8-64.45 °C, 0 ROS 2 messages lost and
      a complete capture.
  - **Observations for the analysis** (descriptive):
    - VOLUNTARY run 2 had 12 cyclictest overflows and a maximum of 8,627 µs, the largest single
      stall in the study.
    - PREEMPT run 1's loop-jitter median was 4.2 µs (8.5 µs at the pin), against 1.6-2.5 µs in
      every other E4 run.
    - Night 2's VOLUNTARY and PREEMPT application-layer tails ran somewhat above night 1's. RT
      matched across the nights.
  - **Restore:** at 06:20:04, `set-temp-limit.sh 70` and a reboot. At 06:20:56 the firmware
    reported `temp_limit=70`. Cooled runs are allowed again.
- **Totals:** 30 VALID runs at 60 °C (10 per kernel) in 32 attempts. Both INVALID runs were
  analyser dropouts. The pilot added 4 runs, not counted.
- **Analysis** (2026-12-02, as fixed in the rule).
  - `analysis/derive.py --out data/derived/runs-e4.csv` covered the baseline, the 12 campaign
    blocks, E2's two K612 throttled blocks and the 6 E4 blocks: 195 runs, no errors. Then
    `analysis/e4_compare.py --runs data/derived/runs-e4.csv` wrote `e4-summary.md`,
    `e4-pairs.csv` and `e4-clock-points.csv`. Figure 12 is `figures.py --only e4`.
  - **Result:** "any differ" is the matching fixed statement. 7 of 9 outcomes match the campaign's
    cooled RQ1 outcomes. The two that differ (PREEMPT vs VOLUNTARY, analyser jitter; PREEMPT_RT vs
    PREEMPT, ROS 2 wake) are both pairs that had already changed at 70 °C. All 9 equal the
    campaign's 70 °C outcomes.
  - The descriptive shift from 70 °C is at most +0.2 µs in any kernel's median. Written up in
    `paper/results.md` (RQ3, "Deeper throttling (E4)") and `paper/discussion.md` 5.3.
