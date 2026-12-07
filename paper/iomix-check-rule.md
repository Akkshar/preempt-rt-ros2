# iomix check: rule (follow-up to the RQ2 iomix finding)

Status: **AGREED 2026-11-19** (user, in chat, "Agree, as written"; room: ceiling fan on, AC off,
window closed), written before any check data exists. Exploratory follow-up; it
does not change any campaign result. Agreed by the user in chat before the runs start (date added
then). Script: `harness/diag/iomix-check.sh`; analysis: `analysis/iomix_check.py`.

## Question

In the campaign, under PREEMPT_RT and only in phase 2 (stress-ng + ROS 2 loop), iomix did about
40 % fewer bogo-ops per CPU second than under the other kernels (`data/derived/stress-breakdown.md`:
median 2,938 cooled, range 2,741-3,052, against 4,967 and 4,936). Is that caused by the ROS 2
workload running beside it, and does the middleware's SCHED_FIFO priority matter?

## Design

- PREEMPT_RT kernel (6.12.105-rt-v2+), cooled setup as in the campaign: `performance` governor,
  Wi-Fi blocked, thermal zone disabled and fan pinned at `FAN_STATE_COOLED`, start below
  `START_TEMP_MAX_C`, 85 °C abort, thermal zone re-enabled on every exit path.
- Load: the campaign's `STRESS_ARGS` from the deployed `params.env`, 600 s per run.
- Three variants, each one run of 600 s:
  - **A, as the campaign's phase 2:** sink + loop nodes, loop SCHED_FIFO 80, middleware
    SCHED_FIFO 45 (`DDS_PRIO`), all other loop settings from `params.env`.
  - **B, middleware at normal priority:** as A but `--dds-prio 0` (the loop thread stays FIFO 80).
  - **C, no ROS 2:** stress-ng alone for the same 600 s.
- 3 runs per variant, interleaved: A B C, B C A, C A B (9 runs, about 1 h 45 min).
- Recorded per run: stress-ng metrics (bogo ops, real, usr, sys), `/proc/softirqs`,
  `/proc/interrupts`, `/proc/stat` and per-thread CPU time of kernel threads (`ps`) before and
  after the 600 s, plus SoC temperature, throttle flags and ARM clock every 0.5 s.
- No laptop contact while the sequence runs; the laptop collects the results afterwards.

## Analysis rule (fixed now)

Primary metric: iomix bogo-ops per CPU second, bogo_ops / (usr + sys), per run.

1. **Reproduction check.** The check is interpretable only if variant A reproduces the campaign:
   A's median within the campaign's PREEMPT_RT phase-2 cooled range (2,741-3,052). Otherwise the
   result is reported as "setup did not reproduce the effect" and nothing below is concluded.
2. **A vs C (does the ROS 2 workload cause it?).** C differs from A if the two variants' 3-run
   ranges do not overlap and the medians differ by at least 10 % of A's median.
   C above A → the effect needs the ROS 2 workload. C like A → it does not (it would then be
   specific to how phase 2 was run in the campaign, to be looked for elsewhere).
3. **A vs B (does the middleware's FIFO priority matter?),** same test. B above A and like C →
   the effect comes from the middleware running at FIFO 45. B like A → priority does not matter;
   the ROS 2 traffic itself, at either priority, is enough.
4. Softirq counts, interrupt counts and kernel-thread CPU time per variant are reported
   descriptively (medians), to show where kernel work moved. They are not tested.
5. The secondary outputs (iomix bogo-ops/s real time, CPU share, the cpu and vm stressors) are
   reported with the same ranges, not tested.

Limits: 3 runs per variant on one kernel and one board; no VOLUNTARY comparison in this check (the
campaign already provides VOLUNTARY and PREEMPT phase-2 values from the same load).
