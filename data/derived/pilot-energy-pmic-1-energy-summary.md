# Energy pilot gates: pilot-energy-pmic-1

Rule: paper/energy-rule.md (AGREED 2026-10-29; gate 4 and the clear-start condition added 2026-11-17 as deviation D3). Script: analysis/energy.py.

Runs: 3; usable (VALID, D2 telemetry, throttled_before 0x0): 3.

| run | status | kernel | thr before | thr after | UV samples | sys W mean | p1 W | p2 W | VBUS mA median | min mA gap | step % | pack share (sample median) | pack_power_share (ratio of means) | max C |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| pilot-energy-pmic-1-cooled-001-20261119T103659Z | VALID | rt | 0x0 | 0x0 | 0 | n/a | n/a | n/a | n/a | n/a | n/a | n/a | n/a | 62.8 |
| pilot-energy-pmic-1-cooled-002-20261119T110137Z | VALID | rt | 0x0 | 0x0 | 0 | n/a | n/a | n/a | n/a | n/a | n/a | n/a | n/a | 62.25 |
| pilot-energy-pmic-1-cooled-003-20261119T112705Z | VALID | rt | 0x0 | 0x0 | 0 | n/a | n/a | n/a | n/a | n/a | n/a | n/a | n/a | 61.7 |

PMIC rail power per run (D4):

| run | rail W mean | p1 W | p2 W | samples | coverage | step % | rails | EXT5V min V |
|---|---|---|---|---|---|---|---|---|
| pilot-energy-pmic-1-cooled-001-20261119T103659Z | 6.984 | 6.902 | 7.068 | 1906 | 100 % | 0.295 % | 0V8_AON 0V8_SW 1V1_SYS 1V8_SYS 3V3_ADC 3V3_DAC 3V3_SYS 3V7_WL_SW DDR_VDD2 DDR_VDDQ HDMI VDD_CORE | 5.096 |
| pilot-energy-pmic-1-cooled-002-20261119T110137Z | 6.945 | 6.884 | 7.008 | 1914 | 100 % | 0.296 % | 0V8_AON 0V8_SW 1V1_SYS 1V8_SYS 3V3_ADC 3V3_DAC 3V3_SYS 3V7_WL_SW DDR_VDD2 DDR_VDDQ HDMI VDD_CORE | 5.093 |
| pilot-energy-pmic-1-cooled-003-20261119T112705Z | 6.949 | 6.902 | 7.01 | 1914 | 100 % | 0.297 % | 0V8_AON 0V8_SW 1V1_SYS 1V8_SYS 3V3_ADC 3V3_DAC 3V3_SYS 3V7_WL_SW DDR_VDD2 DDR_VDDQ HDMI VDD_CORE | 5.096 |

| gate | result | detail |
|---|---|---|
| 1 resolution | PASS | largest per-run summed rail step 0.297 % of the median (limit 1 %) |
| 2 coverage (D4) | PASS | lowest PMIC coverage 100 % of watchdog samples (limit 95 %) |
| 3 noise | PASS | CV of pmic_W_mean = 0.305 % over 3 runs (limit 1.5 %) |
| 4 supply (D3) | PASS | no under-voltage flag or sample in any of 3 runs |

**Overall: PASS.** If FAIL, RQ2 is reported as throughput only and energy as future work.
