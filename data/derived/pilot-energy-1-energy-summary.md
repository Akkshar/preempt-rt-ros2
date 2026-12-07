# Energy pilot gates: pilot-energy-1

Rule: paper/energy-rule.md (AGREED 2026-10-29). Script: analysis/energy.py (written before the data).

Runs: 3; VALID with D2 telemetry: 3.

| run | status | kernel | sys W mean | p1 W | p2 W | VBUS mA median | min mA gap | step % | pack share (sample median) | pack_power_share (ratio of means) | max C |
|---|---|---|---|---|---|---|---|---|---|---|---|
| pilot-energy-1-cooled-001-20261116T143832Z | VALID | preempt | 12.8 | 12.64 | 12.97 | 840 | 2 | 0.238 % | 0.534 % | 0.783 % | 62.25 |
| pilot-energy-1-cooled-002-20261116T150313Z | VALID | preempt | 12.79 | 12.63 | 12.95 | 840 | 2 | 0.238 % | 0.448 % | 0.619 % | 61.15 |
| pilot-energy-1-cooled-003-20261116T152838Z | VALID | preempt | 12.83 | 12.82 | 12.84 | 848 | 2 | 0.236 % | 0.612 % | 0.743 % | 62.25 |

| gate | result | detail |
|---|---|---|
| 1 resolution | PASS | largest per-run step 0.238 % of reading (limit 1 %) |
| 2 pack share | PASS | per-run sample median max 0.612 %; pack_power_share max 0.783 % (limit 5 %) |
| 3 noise | PASS | CV of sys_power_W_mean = 0.184 % over 3 runs (limit 1.5 %) |

**Overall: PASS.** If FAIL, RQ2 is reported as throughput only and energy as future work.
