# E2: the merged PREEMPT_RT model against the pre-merge patch, same board (rule)

Status: **AGREED 2026-11-26 02:52 IST.** The user wrote in chat: "Agree to the E2 rule and take my
sudo now itself". The rule was written and committed (6852537) before any E2 data existed, while the
kernel was still being built. Part of the journal extension
(`paper/journal-extension-plan.md`, E2, option E2b; sequence in `paper/experiment-sequence.md`). It
changes no campaign result.

## Question

On the same Pi 5, harness, load and analysis, does a kernel with the pre-merge, out-of-tree
PREEMPT_RT patch give the same latency tails as our kernel with the merged PREEMPT_RT model?

## Kernels

- **K612**: `6.12.105-rt-v2+`, the campaign's RT kernel. It is the Raspberry Pi vendor tree carrying
  the mainline PREEMPT_RT preemption model (`kernel/build.sh`, `kernel/rt/v2/`).
- **K66**: the Raspberry Pi vendor tree `rpi-6.6.y` at 6.6.78 with kernel.org's
  `patch-6.6.78-rt51` (the out-of-tree patch for exactly that sublevel), built by
  `kernel/build-e2.sh` with the same options as `build.sh` (rt). Its release string is recorded at
  build time. Its own device tree and overlays live in `/boot/firmware/e2/` (`os_prefix`).

**Confounds.** These are stated in the paper, not removed:
- the kernel version (6.6 against 6.12) and the vendor tree's own changes between them;
- the configuration defaults that differ between the two trees' `bcm2712_defconfig`. They are
  listed by the build (`config-diff-vs-6.12-rt.txt`) before any data.

So a difference cannot be attributed to the merge alone, and a match means "alike within these
confounds".

**Note (2026-12-02).** The second confound bullet says more than the build did. `build-e2.sh`
compared only the 23 timing-relevant options chosen by its `KEYS` regex with the 6.12 RT config.
They were identical, so `config-diff-vs-6.12-rt.txt` is empty; it does not list the differing
defaults. `kernel/e2/config-diff-wide.txt`, committed with the build, lists 11 other options in the
scheduler, timer, RCU, cpufreq, cpuidle, IRQ, NUMA and tracing areas, each set in only one config.
The script that made that file is not in the repository. `analysis/kconfig_diff.py` (test
`analysis/test_kconfig_diff.py`) now reproduces both lists from the committed configs: the 23
options are identical, and the wider list has the same 11 lines (`data/derived/e2-config-diff.md`).
In all, 259 set options differ. Both lists come from the build commit (26a0aed, 2026-11-26 02:57
IST), which came before the first E2 data commit (5c8bb01, 2026-11-26 18:06 IST). The rule itself
is not changed.

## Gates

1. **Build (gate 1).** The patch applies to the vendor tree with no rejects, and
   `CONFIG_PREEMPT_RT=y` survives `olddefconfig` (`build-e2.sh` stops otherwise).
2. **Boot (gate 2).** First boot through `tryboot`. The checks are those of the v2 boot check
   (`kernel/v2-boot-check-2026-10-10.txt`):
   - `uname -r` matches the build and `uname -v` shows PREEMPT_RT;
   - root is on `nvme0n1p2`;
   - no NVMe drops, no under-voltage, no failed units, and wlan0 is present.

   Plus: the GPIO chip `pinctrl-rp1` line 27 can be requested, and the ROS 2 loop starts.
3. **Pilot (not counted).** One cooled run per kernel. Both must be VALID by the campaign's own
   checks, with a complete analyser capture.

If gate 1 or 2 fails, E2 stops and the result is reported. Option E2a (Real-time Ubuntu) needs the
user's Ubuntu Pro attach.

## Design

- **Fixed settings.** The frozen `harness/params.env` (unchanged), `run.sh` and `campaign.py` are
  used exactly as in the campaign: the same load, the same 2 × 600 s phases, logic analyser on,
  the same validity checks and re-runs, and an 85 °C abort.
- **Cooled.** 20 VALID runs per kernel, in sub-blocks of 5. The kernel order is ABBA BAAB, with
  A = K612 and B = K66:
  - first half (Thursday, day): K612, K66, K66, K612;
  - second half (Friday, morning): K66, K612, K612, K66.
- **Throttled.** 10 VALID runs per kernel (the plan's reduced option), attended, in sub-blocks of 5
  in the order K66, K612, K612, K66. The settings are the campaign's throttled ones: fan stopped,
  `temp_limit=70`, pre-heat to the first thermal flag, and a reboot before each run.
- **Kernel switching.** The kernel changes only between sub-blocks (`harness/chain.py`), never
  during a run.
- **Room.** The room state is recorded at each sub-block start.
- **Reference arm.** E2 data are compared only within E2. K612 is the reference run in the same
  blocks. Comparisons with the October campaign are descriptive only.

## Analysis rule (fixed now)

The primary metrics and the decision rule are those of `paper/analysis-rule.md`, unchanged:
- **Metrics:** cyclictest p99.99, ROS 2 wake p99.9 and analyser jitter p99.9, per run.
- **Decision:** within each condition, K66 and K612 differ on a metric only if the seeded bootstrap
  95 % CIs of their medians (10,000 resamples) do not overlap **and** the medians differ by at
  least 10 % of the campaign's RT-cooled baseline median (8.70 µs, 7.31 µs and 8.70 µs).

**Interpretation.** These statements are fixed before the data, and only the matching one is
reported:
- **No detectable difference on all three metrics, in both conditions:** on this board, the merged
  model (6.12) and the pre-merge patch (6.6) give tails alike within the confounds above.
- **A difference on any metric:** report which kernel is lower, on which metric and condition, and
  by how much. It is not attributed to the merge alone (confounds).
- **Throttled with 10 runs per kernel:** the intervals are wider than the campaign's (20 runs), and
  the paper says so.

**Descriptive measures.** Maxima and CCDFs; stress-ng throughput per stressor, including iomix
operations per CPU second (E3's metric), with rule 2 applied to throughput as in the campaign's
RQ2; thermal and clock (throttled: median ARM clock over the last 120 s); ROS 2 message loss.

The analysis script is written and tested on synthetic data before the first counted E2 run, and
committed with this rule.

## Limits

One board, one patch version, and a different kernel version. Throttled has 10 runs per kernel.
Exploratory with respect to the campaign: a new session, months later.

## Run record (not part of the rule)

- **Install** (2026-11-26 ~16:55 IST, user present): `sudo bash install-e2.sh ~/e2-stage`. The
  tarball checksum was verified, the files went to `/boot/firmware/e2/`, the modules to
  `/lib/modules/6.6.78-rt51-e2+`, and `config.txt` was not changed.
- **D5 deployed:** `/opt/rtstudy/harness/switch-kernel.sh` now has sha256 `8ac50df0...`. The old one
  is kept as `/opt/rtstudy/switch-kernel.sh.bak-pre-D5-20261126T112605`, outside the harness folder.
  `harness_sha256` changes from `dab65867...` to `ae405dfc...`. Both E2 arms run under the new
  value.
- **Gate 2: PASS** (`kernel/e2/boot-check-2026-11-26.txt`). The first boot went through tryboot
  with `sudo reboot '0 tryboot'`, because systemd 255 refuses `systemctl reboot ARG`; no
  power-cycle was needed.
- **Room for the pilot and the cooled first half:** fan on, AC off, window closed (the user, in
  chat). Campaign cooled runs with the AC off twice reached the 70 °C limit. Such runs are
  INVALID by the campaign's own checks and are re-run as usual.
- **Gate 3 (pilot): PASS** (2026-11-26 17:14-18:05 IST). `data/raw/e2-pilot-k612-1` and
  `data/raw/e2-pilot-k66-1`: one cooled run each, both VALID by the campaign's own checks, each
  with a complete analyser capture (599,999 edges), throttle flags 0x0, hottest 63.4 °C and
  62.3 °C. The switch to K66 by `switch-kernel.sh e2` (D5, via `chain.py`) booted from
  `config.txt` as intended. Pilot runs are not counted. Before the pilot, the logic analyser
  had to be re-plugged by the user (Windows did not see it).
- **Cooled first half** started 18:06 IST (`chain.py` with `e2-cooled-1-order.txt`: K612, K66,
  K66, K612), unattended overnight as approved.
- **Overnight stop.** `e2-k612-cooled-1` finished with 5 VALID runs out of 6 (one INVALID,
  analyser capture incomplete). `e2-k66-cooled-1` had 2 VALID runs, then 3 INVALID ones. Run 3
  lost its capture at about 21:56 IST, and after that Windows no longer saw the analyser: runs 4
  and 5 got "No devices found". The chain was stopped cleanly with `harness/STOP` and exited at
  22:52 IST. The overnight sequencer correctly started nothing more, and the Pi stayed idle on
  K66 until morning.
- **Morning resume** (2026-11-27). The user re-plugged the analyser, and sigrok found fx2lafw
  again (USB instance `5&242A2F40&0&4`). Room: fan on, AC off, window closed (the user, in chat).
  `harness/STOP` was removed. At 06:56 IST, `chain.py` resumed `e2-k66-cooled-1` at 2 of 5,
  followed by `e2-k66-cooled-2` and `e2-k612-cooled-2`. After those, the second half runs under
  the same rules (one resume, and only after an analyser-only budget stop).
- **Cooled runs complete** (2026-11-27 21:04 IST). The first half ended at 12:28, and the day
  sequencer then started the second half (K66, K612, K612, K66) as approved. Every block reached
  5 VALID runs. Totals: K612 had 20 VALID runs out of 21 attempts; K66 had 20 VALID runs out of
  23. All 4 INVALID runs failed on the analyser capture, 3 of them during last night's
  disconnect. After the morning resume, all 33 runs were VALID with complete captures, flags 0x0
  and a hottest point of 64.5 °C. The laptop's cool-down poll timed out twice (13:46 and 16:46);
  both times the go signal followed within a minute. The Pi is left idle on K66. The throttled
  runs (attended) and `e2_compare.py` come later.
- **Throttled block** (2026-11-29 18:48 to 2026-11-30 05:28 IST, attended; the user was present
  and awake throughout).
  - **Approval:** the user, in chat, approved the block with its sudo calls ("Approve"). Those are
    the two `switch-kernel.sh` calls and the campaign's own `sudo -n` calls. Charger in the HAT
    Type-C (user). Room at every sub-block start: fan on, AC off, window closed (user, in chat;
    for sub-block 4 the user's standing statement that the room stays constant).
  - **Launch:** `harness/chain.py --attended` with `e2-throttled-order.txt` (K66, K612, K612,
    K66), started 18:48:53 IST. The Seagate backup that was running on the laptop was stopped by
    PID first, so no laptop job overlapped a capture.
  - **Sub-block 1 (`e2-k66-throttled-1`):** 5 VALID in 7 attempts, 18:48-22:11. Run 2 was INVALID,
    an incomplete capture at 2 MHz: "Device only sent 539761597 samples", about 270 s of 610 s.
    Run 3 was INVALID with "No devices found": Windows no longer saw the analyser, which had been
    visible at 19:47 and was gone by the arm at 20:03. At 20:16-20:17, before run 4 armed, the
    user moved the analyser from a Generic USB Hub (shared with the Seagate drive) to a laptop
    port, and unplugged the Seagate. Every capture after that was complete.
  - **Sub-block 2 (`e2-k612-throttled-1`):** 5 VALID in 5 attempts, 22:11-00:40.
  - **Sub-block 3 (`e2-k612-throttled-2`):** 5 VALID in 5 attempts, 00:40-03:05.
  - **Sub-block 4 (`e2-k66-throttled-2`):** 5 VALID in 5 attempts, 03:06-05:28. The chain ended
    with "chain complete" at 05:28:53, and the Pi is idle on K66.
  - **Totals:** K612 10 VALID in 10 attempts, K66 10 VALID in 12. Both INVALID runs failed on the
    analyser. All 20 VALID runs have complete captures and 0 of 600,000 ROS 2 messages lost.
    They peaked at 71.05-73.25 °C, with a last-120 s median ARM clock of 2,130-2,185 MHz.
  - **Auto-resume:** from 23:43, a laptop-side sequencer (scratch `e2_throttled_seq.py`, the
    user's choice "E2 auto-resume") watched the chain. It would resume a sub-block once, only
    after a budget stop with analyser-only failures, and only once sigrok saw the analyser. It
    did not act. Its log ends with "E2 throttled complete: all 4 sub-blocks have 5 VALID runs".
- **Analysis** (2026-11-30, the user's "Yes, run it").
  - `analysis/derive.py --out data/derived/runs-e2.csv` covered the baseline, the 8 cooled and the
    4 throttled blocks: 90 runs. The untracked `data/derived/runs.csv` was left as it was.
  - **Script correction before any output existed.** The first `e2_compare.py` run stopped at its
    own input check: "baseline check failed for ct_p99.99_us: 87.0 (expected 8.7)". The check
    compared the baseline *median* with the rule's threshold values. The baseline medians are
    87.0, 73.065 and 87.0 µs, and their 10 % thresholds are the rule's 8.70, 7.31 and 8.70 µs.
    The synthetic test had the same mistake built in (synthetic medians of 8.70). The check now
    compares the thresholds, and the test uses real magnitudes. The thresholds the comparison
    uses were always 0.1 × median and did not change. No comparison output had been produced
    before the fix. `analysis/e4_compare.py`, which copied the check, was corrected the same way
    before any E4 data.
  - **Result** (`data/derived/e2-summary.md`, `e2-pairs.csv`). The matching fixed statement: **no
    detectable difference on all three primary metrics in both conditions**. On this board, the
    merged model (6.12) and the pre-merge patch (6.6) give tails alike within the stated
    confounds. Throttled cells have 10 runs, so their intervals are wider than the campaign's.
  - **Process errors (mine), recorded for completeness:**
    - At 20:10:27, while answering a chat message, I ran a USB PnP query inside run 3's armed
      window (20:03:20-20:15:26). The analyser was already gone at 20:03, so the query did not
      cause that run's failure.
    - At about 23:25 I edited `harness/campaign.py` in the repo while the chain was running. A
      hook flagged it, and the edit was reverted before any new `campaign.py` process started.
      `git diff` showed the file identical to HEAD at 23:43. The E4 change was then built in a
      scratch copy and merged only after the block.
