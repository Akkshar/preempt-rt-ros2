# Energy pilot gates: pilot-energy-3

Rule: paper/energy-rule.md (AGREED 2026-10-29; gate 4 and the clear-start condition added 2026-11-17 as deviation D3). Script: analysis/energy.py.

Runs: 3; usable (VALID, D2 telemetry, throttled_before 0x0): 0.

| run | status | kernel | thr before | thr after | UV samples | sys W mean | p1 W | p2 W | VBUS mA median | min mA gap | step % | pack share (sample median) | pack_power_share (ratio of means) | max C |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| pilot-energy-3-cooled-001-20261118T165753Z | VALID | voluntary | 0x0 | 0x0 | 0 | n/a | n/a | n/a | n/a | n/a | n/a | n/a | n/a | 62.25 |
| pilot-energy-3-cooled-002-20261118T172228Z | VALID | voluntary | 0x0 | 0x0 | 0 | n/a | n/a | n/a | n/a | n/a | n/a | n/a | n/a | 62.8 |
| pilot-energy-3-cooled-003-20261118T174738Z | VALID | voluntary | 0x0 | 0x0 | 0 | n/a | n/a | n/a | n/a | n/a | n/a | n/a | n/a | 62.25 |

| gate | result | detail |
|---|---|---|
| 1 resolution | FAIL | no usable VBUS current readings |
| 2 pack share | FAIL | pack share not computable |
| 3 noise | FAIL | needs >= 3 VALID D2 runs on one kernel (have 0, kernels []) |
| 4 supply (D3) | PASS | no under-voltage flag or sample in any of 3 runs |

**Overall: FAIL.** If FAIL, RQ2 is reported as throughput only and energy as future work.
