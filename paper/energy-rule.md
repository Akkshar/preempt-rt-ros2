# Energy analysis rule (RQ2, deviation D2)

Status: **AGREED 2026-10-29** (user, in chat: smallest difference of interest 3 %; the rest as
proposed the same day). Written and agreed before any energy-block data exists (no energy pilot or
energy run has been made). It is not changed after the energy data has been seen; any later change
is reported as a deviation. It complements
`paper/analysis-rule.md`, which covers the latency layers and throughput.

## Measurement

- Energy is **system input power through the UPS HAT**: VBUS power (charger side) minus the power
  going into the pack (pack current > 0 = charging), sampled with the watchdog telemetry
  (~1.7 samples/s). It includes the HAT's conversion losses (limitation 1) and is valid only for
  comparing kernels on this stack. Per run: `sys_power_W_mean` over the two measured phases, and per
  phase (`analysis/rtstats.py`, `watchdog_summary`).
- Charger connected for the whole block; harness with deviation D2 (watchdog reads VBUS mA); cooled
  condition only; logic analyser off (energy does not need it, and it keeps the laptop free).
- The block is **not** comparable with the campaign: it may run at another location and room state.
  Its latency numbers are never pooled with the campaign's.

## Design: rounds of three

- A **round** is three consecutive runs, one per kernel. The order rotates across rounds
  (round 1: VOLUNTARY, PREEMPT, RT; round 2: PREEMPT, RT, VOLUNTARY; round 3: RT, VOLUNTARY,
  PREEMPT; then repeat), so no kernel always runs first or last.
- Target: **10 complete rounds** (30 runs). A session may stop at any round boundary.
- The room state (fan, AC, window) is noted at the start of each session. A round counts only if
  all three runs are VALID and the room state did not change during it (the person present notes
  any change; a round with a change is kept on disk but excluded).

## Pilot gate (before the block)

The block runs only if a short pilot shows the measurement can resolve the effect:

1. **Resolution:** the VBUS current reading changes in steps no larger than 1 % of the reading
   under the study load.
2. **Pack share:** the pack's share of system power (`pack_power_share`) has a median below 5 %
   per run (the pack must be nearly idle so the sum is trustworthy).
3. **Noise:** across the pilot's repeated runs of one kernel, the coefficient of variation of
   `sys_power_W_mean` is below half the smallest difference of interest below.

If any check fails, RQ2 is reported as throughput only and energy as future work.

## Comparison

- Primary metric: `sys_power_W_mean` (W) over the measured phases. Secondary: energy per unit work,
  phase-1 mean system power divided by phase-1 cpu bogo-ops/s (J per bogo-op).
- For each kernel pair, the **paired difference** is taken within each counted round, so each
  comparison uses runs measured within about 80 minutes of each other.
- A difference is **real** only if both hold: the seeded bootstrap 95 % CI of the median paired
  difference (10,000 resamples, seed as in `analysis/baseline.py`) excludes 0, **and** the median
  paired difference is at least the **smallest difference of interest: 3 % of the median
  `sys_power_W_mean` across all counted runs** (user decision 2026-10-29).
- Otherwise: "no detectable difference", with the interval shown.

Why 3 % and not the 10 % of the latency rule: at full CPU load, power is expected to differ little
between preemption models, and a few percent of energy per unit of work is already a meaningful cost.
The pilot's noise check (gate 3) tests whether 3 % is resolvable on this stack.

## Amendment D3 (2026-11-17, user OK in chat; made AFTER energy data had been seen)

This is a deviation from the rule above, reported as such. It tightens validity only; the design,
metrics, smallest difference of interest and comparison are unchanged.

What prompted it: in the first block session (`energy-1`), 3 of 8 runs were INVALID with Pi
under-voltage, while the HAT's input stayed steady. All three `pilot-energy-1` runs had started with
the sticky under-voltage bit already set, so the pilot's validity check could not see new events.
Its PASS therefore said nothing about the supply.

1. **Clear start.** A run counts (pilot or block) only if `throttled_before` is 0x0. The harness
   reboots the Pi before a run whenever any flag is set (`require_clear_flags` in the block spec).
2. **Pilot gate 4, supply.** Over every pilot run, VALID or not: no under-voltage flag in
   `throttled_before` / `throttled_after` and no watchdog sample with under-voltage-now. One event
   fails the gate.
3. **Consequence.** `pilot-energy-1` no longer qualifies the block: a new pilot (`pilot-energy-2`)
   must pass all four gates. `energy-1` session 1 is kept on disk and reported, but not used in the
   comparison. A new block (`energy-2`) starts from round 1. If gate 4 fails, the hardware (HAT 5 V
   output and its contact to the Pi) is checked before any further energy run. If under-voltage
   cannot be removed, the "if any check fails" clause above applies: RQ2 is reported as throughput
   only, and energy as future work.

## Outcome (2026-11-19, user decision in chat): energy reported as future work

(Superseded for the paper by Deviation D4 and its result below. This outcome still describes the
D2 HAT measurement, which was never completed.)

The energy block was not completed. Following the rule above ("If any check fails, RQ2 is reported
as throughput only and energy as future work"), RQ2 is reported as throughput only.

What happened, in order (all raw data kept; nothing from these blocks enters a comparison):

1. `pilot-energy-1` (2026-11-16) passed gates 1-3, but every run started with sticky under-voltage
   already set, so it never tested the supply (Amendment D3).
2. `energy-1` session 1 (2026-11-16/17): 3 of 8 runs INVALID with Pi under-voltage; stopped in
   round 2 when ssh timed out.
3. `pilot-energy-2` (2026-11-17, D3 on): gates 1-4 PASS. `energy-2` session 1 the same afternoon:
   both attempts at the first run INVALID with under-voltage despite clear start flags; stopped.
4. Diagnosis (`data/raw/ups-hat/2026-11-17_diag-5v-baseline/`): the Pi's 5 V input (PMIC EXT5V)
   sat around 4.9 V and fell to 4.524 V under the study load, against 5.10-5.12 V right after the
   2026-11-15 remount. Realigning the HAT's pogo pins (2026-11-18) restored it: no under-voltage,
   minimum 5.020 V under the same load (`2026-11-18_diag-5v-after-reseat-2/`).
5. `pilot-energy-3` (2026-11-18, after the realignment): 3/3 VALID, gate 4 (supply) PASS, but the
   HAT's fuel gauge no longer answered on I2C (0x2d absent), so no power was logged and gates 1-3
   FAIL. A full HAT power cycle, pressing on the pogo corner, and a full disassembly and
   reassembly did not bring the gauge back (`2026-11-19_i2c-probe-after-pilot3/`).

The measurement method depends on the gauge; without it there is no energy measurement on this
stack. Restoring it (repair or replacement of the HAT) or a different instrument (an inline USB-C
power meter, which would be a new deviation with its own pilot) is left as future work.

## Deviation D4 (AGREED 2026-11-19, user in chat "Agree to D4"; written before any D4 data): PMIC rail power

After the outcome above, the user asked whether legitimate energy data could still be collected.
The Raspberry Pi 5's power-management IC (PMIC) reports voltage and current for its own supply
rails (`vcgencmd pmic_read_adc`: VDD_CORE, the DDR rails, 3V3_SYS, 1V8_SYS, 1V1_SYS, 0V8_SW, ...).
D4 measures energy as that **PMIC rail power** instead of the HAT's input power.

- **What it measures.** Per sample, the sum of current × voltage over every channel the PMIC
  reports as a pair (NAME_A, NAME_V). Channels without a pair, such as EXT5V_V (the 5 V input
  voltage), are not summed. This is the power of the SoC, memory and on-board rails; it excludes
  what is fed directly from 5 V (USB, the fan, the NVMe adapter's own regulator, the HAT) and the
  PMIC's own conversion losses. It is therefore reported as "PMIC rail power", never as board or
  system power, and is never compared with the HAT figures (D2) or with other platforms.
- **Accuracy.** The PMIC's ADC accuracy against a reference meter is not known and cannot be
  checked on this stack now. The method relies only on stability and resolution within one
  board, which the pilot tests. Absolute watts are reported with that caveat.
- **Recording.** `watchdog.sh` adds one `vcgencmd pmic_read_adc` per sample (every 0.5 s) and writes
  every channel, as printed, to `pmic.csv` beside `watchdog.csv`. A failed read is skipped and
  never stops the watchdog. The read costs a little CPU time in every run, identically for all
  kernels (the watchdog already makes two vcgencmd calls per sample). Tested in WSL with a fake
  `vcgencmd` (`harness/tests/test-watchdog-pmic.sh`, 7/7).
- **Gates (pilot, analysis/energy.py `--source pmic`).** 1. Resolution: the summed per-rail current
  step (smallest gap between distinct readings × the rail's median voltage) ≤ 1 % of the median
  rail power, in every usable run. 2. Coverage (replaces pack share, which has no meaning here):
  PMIC readings for ≥ 95 % of the watchdog samples in the measured window, in every VALID run.
  3. Noise: CV of `pmic_W_mean` < 1.5 % over ≥ 3 usable runs on one kernel. 4. Supply: as D3.
  D3's clear-start condition applies to every counted run.
- **Design and comparison:** unchanged (rounds of three in rotating order, paired differences,
  bootstrap 95 % CI, SDI 3 % of the median `pmic_W_mean`; secondary `pmic_W_p1` / phase-1 cpu
  bogo-ops/s). New names: pilot `pilot-energy-pmic-1`, block `energy-4` (energy-1 and energy-2 hold
  the HAT data; energy-3 was planned and never run).
- **Validity check of the setup in the pilot:** the HAT gauge is gone, so `watchdog.csv` keeps empty
  gauge columns; that is expected under D4 and not a fault.

## Result under D4 (2026-11-20; analysed with the rule unchanged)

- Pilot `pilot-energy-pmic-1` (2026-11-19, 3 RT runs): gates 1-4 PASS (step 0.297 %, coverage
  100 %, CV 0.305 %, no under-voltage; `data/derived/pilot-energy-pmic-1-energy-summary.md`).
  The first automatic gate check crashed on a bug (the HAT-only gate-3 code ran on the absent
  gauge's empty values). The fix only skips that computation and changes no gate
  (`analysis/energy.py`, commit a17c240, with a test that reproduces the crash). The check
  passed after the fix, and the block started 3 minutes later than planned.
- Block `energy-4` (2026-11-19 17:25 to 2026-11-20 06:20, unattended, room unchanged per the room
  log and the user's report afterwards): 30/30 VALID, 10/10 rounds counted
  (`data/derived/energy-4-energy-summary.md`).
- Primary, PMIC rail power: all three pairs **no detectable difference**. Median paired differences
  were +0.225 %, +0.087 % and −0.016 %; every 95 % CI includes 0 and lies within ±0.05 W, against
  an SDI of 0.2083 W.
- Secondary, J per cpu bogo-op (phase 1): all pairs below the SDI, so **no detectable difference**.
  VOLUNTARY − PREEMPT_RT and PREEMPT − PREEMPT_RT were +2.06 % and +1.94 %, with CIs that exclude
  0. They are reported descriptively only.
