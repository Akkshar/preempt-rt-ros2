# Energy pilot gates: pilot-energy-2

Rule: paper/energy-rule.md (AGREED 2026-10-29; gate 4 and the clear-start condition added 2026-11-17 as deviation D3). Script: analysis/energy.py.

Runs: 3; usable (VALID, D2 telemetry, throttled_before 0x0): 3.

| run | status | kernel | thr before | thr after | UV samples | sys W mean | p1 W | p2 W | VBUS mA median | min mA gap | step % | pack share (sample median) | pack_power_share (ratio of means) | max C |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| pilot-energy-2-cooled-001-20261117T072718Z | VALID | rt | 0x0 | 0x0 | 0 | 12.94 | 12.85 | 13.06 | 856 | 2 | 0.234 % | 0.451 % | 0.636 % | 62.25 |
| pilot-energy-2-cooled-002-20261117T075152Z | VALID | rt | 0x0 | 0x0 | 0 | 12.99 | 12.96 | 13.04 | 860 | 2 | 0.233 % | 0.421 % | 0.608 % | 62.25 |
| pilot-energy-2-cooled-003-20261117T081702Z | VALID | rt | 0x0 | 0x0 | 0 | 13.03 | 12.99 | 13.08 | 866 | 2 | 0.231 % | 0.44 % | 0.673 % | 62.25 |

| gate | result | detail |
|---|---|---|
| 1 resolution | PASS | largest per-run step 0.234 % of reading (limit 1 %) |
| 2 pack share | PASS | per-run sample median max 0.451 %; pack_power_share max 0.673 % (limit 5 %) |
| 3 noise | PASS | CV of sys_power_W_mean = 0.329 % over 3 runs (limit 1.5 %) |
| 4 supply (D3) | PASS | no under-voltage flag or sample in any of 3 runs |

**Overall: PASS.** If FAIL, RQ2 is reported as throughput only and energy as future work.
