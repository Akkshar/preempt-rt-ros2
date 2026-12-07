# iomix check 2: rule (exploratory replication of check 1)

Status: **AGREED 2026-11-24** (user in chat, "Agree, start now"; room: ceiling fan on, AC off, window
closed), written before any check-2 data exists; started 2026-11-24 02:48 IST as
`/var/lib/rtstudy/iomix-check2-20261123T2118`. It is written *after* check 1's data had been seen, and says so: the one
change from check 1 (the reproduction criterion) was chosen with check 1's result known. Like check 1,
it is exploratory and changes no campaign result. Script: `harness/diag/iomix-check.sh` (unchanged);
analysis: `analysis/iomix_check.py --rule2`.

## Why a second check

Check 1 (`paper/iomix-check-rule.md`, `data/derived/iomix-check-20261119T1357.md`) allowed no
conclusion. Its reproduction step required variant A's median (3,118 iomix bogo-ops per CPU second)
to fall inside the campaign's PREEMPT_RT phase-2 cooled **min-max range** (2,741-3,052). A was 2 %
above that range. A min-max range from one campaign session is a narrow target for a run made
weeks later. The question is whether the **effect** reappears: PREEMPT_RT phase-2 iomix being far
below the other kernels' 4,967 (VOLUNTARY) and 4,936 (PREEMPT). Check 2 tests that directly, with
more runs.

## Design (as check 1, more runs)

- PREEMPT_RT kernel (6.12.105-rt-v2+). Cooled setup, load, phase length (600 s), 85 C abort and
  restore-on-exit are exactly as in check 1 (same script, unchanged).
- Variants as check 1: **A** campaign phase 2 (loop FIFO 80, middleware FIFO 45); **B** middleware at
  normal priority (`--dds-prio 0`); **C** stress-ng alone.
- **5 runs per variant, 15 runs**, interleaved `A B C B C A C A B A B C B C A` (about 2 h 50 min).
- Recorded per run: as check 1 (stress-ng metrics, softirqs, interrupts, /proc/stat, kernel-thread
  CPU time, temperature, throttle flags, ARM clock).
- No laptop contact while the sequence runs.

## Analysis rule (fixed now)

Primary metric: iomix bogo-ops per CPU second, bogo_ops / (usr + sys), per run (as check 1).

1. **Effect present (replaces check 1's reproduction step).** The check is interpretable only if A's
   median is at least 10 % below the lower of the campaign's VOLUNTARY and PREEMPT phase-2 cooled
   medians: A median <= 0.9 x 4,936 = **4,442**. Otherwise: "effect not present in this session";
   nothing below is concluded.
2. **A vs C** and 3. **A vs B**: exactly as check 1. Two variants differ if their 5-run ranges do
   not overlap **and** their medians differ by at least 10 % of A's median. The interpretations are
   as in check 1: C above A means the effect needs the ROS 2 workload, and B like A means the
   middleware's FIFO priority does not matter.
4. Softirq, interrupt and kernel-thread counters, and the secondary throughput figures, are
   reported descriptively, as in check 1.
5. Check 1 and check 2 are reported side by side. Check 1's outcome ("no conclusion") stands and is
   not re-analysed with this rule.

Limits: one kernel and one board; 5 runs per variant; this is an exploratory follow-up of a campaign
finding, not a campaign result.

## Outcome (2026-11-24, applied as written)

All 15 runs completed (ended 05:44 IST, no abort, no throttling). Source:
`data/derived/iomix-check2-20261123T2118.md`.

- Step 1: A's median was 3,036 ≤ 4,442, so the effect is present.
- Step 2: A vs C differ (C 4,434; ranges do not overlap; gap 1,398 against a threshold of 304).
- Step 3: A vs B show no detectable difference (B 2,958; the ranges do not overlap, but the gap of
  78 is under 304).

Reported in `paper/results.md` (RQ1, beside check 1).
