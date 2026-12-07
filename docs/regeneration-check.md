# Regeneration check

Every command that writes `data/derived/` was run again on the redacted raw data of this
release, in a tree whose `data/derived/` had been emptied first. Each output was compared with
the private repository's committed `data/derived/` (written by `release/regen_check.py`).

- Date (UTC): 2026-12-07 16:14
- Platform: Linux 6.18.33.2-microsoft-standard-WSL2 (x86_64), Python 3.12.3, matplotlib 3.6.3
- Result: **FAIL**. data/derived: 54 files compared, 24 byte-identical, 25 identical after CRLF -> LF (as git stores them), 5 different or missing; 0 unexpected extra files.
- None of the 5 differences comes from the redaction. Four files were committed before a later
  change to their script, and one echoes a Windows path. Run with the script version that wrote
  them, all 5 match. See "The five differences" at the end (added by hand after the run).

## Commands

Exit codes other than 0 are the scripts' own verdict codes (for example a pilot gate that
failed, as recorded in its output); the comparison below is the check.

| # | command | exit | seconds |
|---|---|---|---|
| 1 | `analysis/derive.py baseline-rt-cooled-1 campaign-preempt-cooled-a campaign-preempt-cooled-b campaign-preempt-throttled-a campaign-preempt-throttled-b campaign-rt-cooled-a campaign-rt-cooled-b campaign-rt-throttled-a campaign-rt-throttled-b campaign-voluntary-cooled-a campaign-voluntary-cooled-b campaign-voluntary-throttled-a campaign-voluntary-throttled-b` | 0 | 953 |
| 2 | `analysis/derive.py --out data/derived/runs-e2.csv baseline-rt-cooled-1 e2-k612-cooled-1 e2-k612-cooled-2 e2-k612-cooled-3 e2-k612-cooled-4 e2-k66-cooled-1 e2-k66-cooled-2 e2-k66-cooled-3 e2-k66-cooled-4 e2-k612-throttled-1 e2-k612-throttled-2 e2-k66-throttled-1 e2-k66-throttled-2` | 0 | 592 |
| 3 | `analysis/derive.py --out data/derived/runs-e4.csv baseline-rt-cooled-1 campaign-voluntary-cooled-a campaign-voluntary-cooled-b campaign-voluntary-throttled-a campaign-voluntary-throttled-b campaign-preempt-cooled-a campaign-preempt-cooled-b campaign-preempt-throttled-a campaign-preempt-throttled-b campaign-rt-cooled-a campaign-rt-cooled-b campaign-rt-throttled-a campaign-rt-throttled-b e2-k612-throttled-1 e2-k612-throttled-2 e4-60-rt-1 e4-60-rt-2 e4-60-preempt-1 e4-60-preempt-2 e4-60-voluntary-1 e4-60-voluntary-2` | 0 | 1273 |
| 4 | `analysis/derive.py --out data/derived/runs-e5a.csv baseline-rt-cooled-1 campaign-rt-cooled-a campaign-rt-cooled-b e2-k612-cooled-1 e2-k612-cooled-2 e2-k612-cooled-3 e2-k612-cooled-4 e5a-a-1 e5a-b-1 e5a-b-2 e5a-a-2` | 0 | 487 |
| 5 | `analysis/fan_levels.py` | 0 | 4 |
| 6 | `analysis/baseline.py baseline-rt-cooled-1` | 0 | 128 |
| 7 | `analysis/gate.py baseline-rt-cooled-1` | 0 | 141 |
| 8 | `analysis/compare.py` | 0 | 2 |
| 9 | `analysis/campaign_uv_check.py` | 0 | 3 |
| 10 | `analysis/stress_breakdown.py` | 0 | 4 |
| 11 | `analysis/kconfig_diff.py` | 0 | 0 |
| 12 | `analysis/e2_compare.py --runs data/derived/runs-e2.csv` | 0 | 1 |
| 13 | `analysis/stress_breakdown.py --set e2` | 0 | 2 |
| 14 | `analysis/iomix_check.py data/raw/iomix-check-20261119T1357` | 0 | 83 |
| 15 | `analysis/iomix_check.py data/raw/iomix-check2-20261123T2118 --rule2` | 0 | 163 |
| 16 | `analysis/iomix_check.py data/raw/e3-pilot-20261125T1845 --rule3 --gate` | 3 | 9 |
| 17 | `analysis/iomix_check.py data/raw/e3-pilot2-20261125T1919 --rule3 --gate` | 0 | 24 |
| 18 | `analysis/iomix_check.py data/raw/e3-main-20261125T1946 --rule3 --method subnet` | 0 | 338 |
| 19 | `analysis/iomix_check.py data/raw/e3-part2-20261126T0634 --rule3 --method subnet --kernel preempt --part1 data/raw/e3-main-20261125T1946` | 0 | 633 |
| 20 | `harness/e4_sequence.py gate` | 0 | 24 |
| 21 | `analysis/e4_compare.py --runs data/derived/runs-e4.csv` | 0 | 2 |
| 22 | `harness/e5a_sequence.py gate` | 0 | 0 |
| 23 | `analysis/e5a_compare.py` | 0 | 1 |
| 24 | `analysis/energy.py pilot pilot-energy-1` | 3 | 16 |
| 25 | `analysis/energy.py pilot pilot-energy-2` | 0 | 14 |
| 26 | `analysis/energy.py pilot pilot-energy-3` | 3 | 13 |
| 27 | `analysis/energy.py pilot pilot-energy-pmic-1 --source pmic` | 0 | 15 |
| 28 | `analysis/energy.py block --glob energy-4-r* --source pmic` | 0 | 157 |
| 29 | `analysis/energy4_descriptives.py` | 0 | 0 |
| 30 | `analysis/x86_compare.py data/raw/x86-e1-2026-11-29/x86-sequence-20261129T153840/runs` | 0 | 131 |
| 31 | `analysis/stress_breakdown.py --set x86` | 0 | 1 |
| 32 | `analysis/x86_run_summary.py data/raw/x86-final-2026-11-22/final-check-20261122T022512/check-x86-20261122T022155 data/derived/x86-check-20261122T022155-summary.md` | 0 | 1 |
| 33 | `analysis/x86_run_summary.py data/raw/x86-setup-2026-11-22/dryrun-now-x86-20261121T201318/dryrun-now-x86-20261121T201318 data/derived/x86-dryrun-now-20261121T201318-summary.md` | 0 | 1 |

Total: 87.0 min.

## data/derived

| file | result |
|---|---|
| `baseline-rt-cooled-1-gate.txt` | identical |
| `baseline-rt-cooled-1-noise.csv` | identical (LF) |
| `campaign-uv-check.txt` | identical |
| `compare-configs.csv` | identical (LF) |
| `compare-pairs.csv` | identical (LF) |
| `compare-summary.md` | identical |
| `e2-config-diff.md` | identical |
| `e2-pairs.csv` | identical (LF) |
| `e2-stress-breakdown.csv` | identical (LF) |
| `e2-stress-breakdown.md` | identical |
| `e2-summary.md` | identical |
| `e3-main-20261125T1946.csv` | identical (LF) |
| `e3-main-20261125T1946.md` | identical |
| `e3-part2-20261126T0634.csv` | identical (LF) |
| `e3-part2-20261126T0634.md` | DIFFERS |
| `e3-pilot-20261125T1845.csv` | identical (LF) |
| `e3-pilot-20261125T1845.md` | DIFFERS |
| `e3-pilot2-20261125T1919.csv` | identical (LF) |
| `e3-pilot2-20261125T1919.md` | identical |
| `e4-clock-points.csv` | identical (LF) |
| `e4-pairs.csv` | identical (LF) |
| `e4-pilot-gate.md` | identical |
| `e4-summary.md` | identical |
| `e5a-pairs.csv` | identical (LF) |
| `e5a-pilot-gate.md` | identical |
| `e5a-summary.md` | identical |
| `energy-4-descriptives.md` | identical |
| `energy-4-energy-runs.csv` | identical (LF) |
| `energy-4-energy-summary.md` | identical |
| `fan-levels.csv` | identical (LF) |
| `iomix-check-20261119T1357.csv` | DIFFERS |
| `iomix-check-20261119T1357.md` | identical |
| `iomix-check2-20261123T2118.csv` | identical (LF) |
| `iomix-check2-20261123T2118.md` | identical |
| `pilot-energy-1-energy-runs.csv` | DIFFERS |
| `pilot-energy-1-energy-summary.md` | DIFFERS |
| `pilot-energy-2-energy-runs.csv` | identical (LF) |
| `pilot-energy-2-energy-summary.md` | identical |
| `pilot-energy-3-energy-runs.csv` | identical (LF) |
| `pilot-energy-3-energy-summary.md` | identical |
| `pilot-energy-pmic-1-energy-runs.csv` | identical (LF) |
| `pilot-energy-pmic-1-energy-summary.md` | identical |
| `runs-e2.csv` | identical (LF) |
| `runs-e4.csv` | identical (LF) |
| `runs-e5a.csv` | identical (LF) |
| `runs.csv` | identical (LF) |
| `stress-breakdown.csv` | identical (LF) |
| `stress-breakdown.md` | identical |
| `x86-check-20261122T022155-summary.md` | identical |
| `x86-compare.md` | identical |
| `x86-dryrun-now-20261121T201318-summary.md` | identical |
| `x86-runs.csv` | identical (LF) |
| `x86-stress-breakdown.csv` | identical (LF) |
| `x86-stress-breakdown.md` | identical |

First differences in `e3-part2-20261126T0634.md`:

```diff
--- reference
+++ regenerated
@@ -3 +3 @@
-Rule: `paper/e3-part2-rule.md`. Script: `analysis/iomix_check.py` --rule3 --method subnet --kernel preempt --part1 data\raw\e3-main-20261125T1946 (written before the data).
+Rule: `paper/e3-part2-rule.md`. Script: `analysis/iomix_check.py` --rule3 --method subnet --kernel preempt --part1 data/raw/e3-main-20261125T1946 (written before the data).
```

First differences in `e3-pilot-20261125T1845.md`:

```diff
--- reference
+++ regenerated
@@ -3 +3 @@
-Rule: `paper/e3-transport-rule.md` (pilot gate).
+Rule: `paper/e3-transport-rule.md` (pilot gate; E3-D1).
@@ -4,0 +5 @@
+### Method env (reference A, shared memory S, UDP U)
@@ -8,0 +10,2 @@
+Method env: FAIL
+
```

First differences in `iomix-check-20261119T1357.csv`:

```diff
--- reference
+++ regenerated
@@ -1,10 +1,10 @@
-run,variant,iomix_ops_per_real_s,iomix_cpu_share,iomix_ops_per_cpu_s,iomix_sys_frac,cpu_ops_per_real_s,cpu_cpu_share,cpu_ops_per_cpu_s,cpu_sys_frac,vm_ops_per_real_s,vm_cpu_share,vm_ops_per_cpu_s,vm_sys_frac,softirq_HI,softirq_TIMER,softirq_NET_TX,softirq_NET_RX,softirq_BLOCK,softirq_IRQ_POLL,softirq_TASKLET,softirq_SCHED,softirq_HRTIMER,softirq_RCU,kcpu_s_kworker,kcpu_s_rcu,kcpu_s_ksoftirqd,kcpu_s_irq threads,temp_max_C,arm_min_MHz,throttled_after,start_temp_C
-01-A,A,572.8236061297686,0.19223997391587871,2979.7320217096335,0.7967265943012212,85.64371769999511,2.059391251895205,41.586909539981484,0.08340655947942148,21423.015717732993,0.4842822670058044,44236.63052993065,0.17833815904652886,0,75540,0,14261,4,0,0,37524,163495,0,4,5,0,17,62.25,2400.0,0x0,44.1
-02-B,B,533.8795855867596,0.17953020134228187,2973.759187006624,0.7424008710643317,89.551874114255,2.1025428008275098,42.59217652026373,0.01930690384511091,21156.89545624868,0.4908685097994494,43100.94258214404,0.12263524726186525,0,71800,0,14155,4,0,0,39512,195317,0,7,9,5,18,62.25,2400.0,0x0,44.65
-03-C,C,957.569635345941,0.21720266286887688,4408.64592863678,0.7512198841110095,121.00067904403849,2.88058762152404,42.005554054287146,0.0051860838167737035,27298.665209326973,0.6996058558558559,39020.0639128891,0.12363593324653803,0,73701,0,442,4,0,0,28794,280992,0,12,10,4,29,61.15,2400.0,0x0,44.1
-04-B,B,559.1919783833056,0.1879415307484455,2975.3507708297243,0.7581846526935735,89.13153223573859,2.094060937678115,42.563962983124654,0.024651994711874948,21866.565691112522,0.5095356753147342,42914.69027680113,0.12472032218883848,0,71966,0,14191,4,0,0,37041,203781,0,8,8,7,18,61.15,2400.0,0x0,44.65
-05-C,C,974.0476229929245,0.21823062519677208,4463.386484434321,0.7494305239179956,122.48980674246693,2.888537143235986,42.4054809297842,0.005112550709502689,26427.48429445209,0.6885908932685774,38379.07900438111,0.12541524240527657,0,74445,0,497,4,0,0,28825,286734,0,12,10,4,30,61.15,2400.0,0x0,44.65
-06-A,A,610.3392068330372,0.19524360625275067,3126.039405576891,0.7843546501920187,85.72523315724254,2.067207982782234,41.469089647121926,0.03652611487072706,21934.169600938963,0.49941314553990607,43919.88836662749,0.12619140880010443,0,74114,0,14175,4,0,0,33834,173157,0,10,6,1,19,62.25,2400.0,0x0,45.2
-07-C,C,984.0889124633262,0.21831954781282636,4507.562068180092,0.7523346746640346,120.74230016908133,2.8819414514471378,41.89616694275722,0.005130682863979385,27194.49203797909,0.6965981209299242,39038.997121720306,0.12233878065605748,0,74239,0,484,4,0,0,28620,289955,0,14,10,5,28,61.15,2400.0,0x0,46.3
-08-A,A,611.2509167956972,0.19605574117838806,3117.740460553662,0.7853520658408846,85.99093665438659,2.068610830371988,41.56941237657702,0.03773807929015532,21885.423695662805,0.5013772757648364,43650.60953805142,0.12496342771691427,0,74174,0,14177,4,0,0,32996,172703,0,6,8,2,20,61.15,2400.0,0x0,47.4
```

First differences in `pilot-energy-1-energy-runs.csv`:

```diff
--- reference
+++ regenerated
@@ -1,4 +1,4 @@
-block,run_id,status,kernel,sys_power_W_mean,sys_power_W_p1,sys_power_W_p2,pack_power_share,sys_energy_J,bogo_s_cpu_p1,temp_max_C,fan_rpm_median,throttled_flags_seen,model,harness_sha256,d2,gauge_samples,vbus_mA_median,vbus_mA_distinct,vbus_mA_min_gap,vbus_step_frac,pack_share_sample_median,vbus_mV_median,bat_mV_median,J_per_cpu_bogo_op_p1
-pilot-energy-1,pilot-energy-1-cooled-001-20261116T143832Z,VALID,6.12.105-preempt-v2+,12.800107267193498,12.64197834418146,12.966755225296444,0.00782586863448085,15443.371848573332,112.9,62.25,8275.0,0x0,preempt,fde481e0f29b8dca8dede017f9d140152d92ec557cb30204d10d7285fc802ddd,True,1272,840.0,164,2,0.002380952380952381,0.0053415969780300655,15054.0,16680.0,0.11197500747724942
-pilot-energy-1,pilot-energy-1-cooled-002-20261116T150313Z,VALID,6.12.105-preempt-v2+,12.788399573019055,12.62604364461994,12.95183143014706,0.006189323342316407,15412.869009683238,113.09,61.15,8660.5,0x0,preempt,fde481e0f29b8dca8dede017f9d140152d92ec557cb30204d10d7285fc802ddd,True,1290,840.0,194,2,0.002380952380952381,0.004475385637624032,15043.0,16681.0,0.11164597793456486
-pilot-energy-1,pilot-energy-1-cooled-003-20261116T152838Z,VALID,6.12.105-preempt-v2+,12.833821738082506,12.821154343873518,12.8374552125,0.007434300061620776,15479.10641748366,114.92,62.25,8246,0x0,preempt,fde481e0f29b8dca8dede017f9d140152d92ec557cb30204d10d7285fc802ddd,True,1257,848,190,2,0.0023584905660377358,0.006121151162453612,15043,16681,0.11156590971000277
+block,run_id,status,kernel,sys_power_W_mean,sys_power_W_p1,sys_power_W_p2,pack_power_share,sys_energy_J,bogo_s_cpu_p1,temp_max_C,fan_rpm_median,throttled_flags_seen,model,harness_sha256,throttled_before,throttled_after,uv_now_samples,d2,gauge_samples,vbus_mA_median,vbus_mA_distinct,vbus_mA_min_gap,vbus_step_frac,pack_share_sample_median,vbus_mV_median,bat_mV_median,J_per_cpu_bogo_op_p1
+pilot-energy-1,pilot-energy-1-cooled-001-20261116T143832Z,VALID,6.12.105-preempt-v2+,12.800107267193498,12.64197834418146,12.966755225296444,0.00782586863448085,15443.371848573332,112.9,62.25,8275.0,0x0,preempt,fde481e0f29b8dca8dede017f9d140152d92ec557cb30204d10d7285fc802ddd,0x50000,0x50000,0,True,1272,840.0,164,2,0.002380952380952381,0.0053415969780300655,15054.0,16680.0,0.11197500747724942
+pilot-energy-1,pilot-energy-1-cooled-002-20261116T150313Z,VALID,6.12.105-preempt-v2+,12.788399573019055,12.62604364461994,12.95183143014706,0.006189323342316407,15412.869009683238,113.09,61.15,8660.5,0x0,preempt,fde481e0f29b8dca8dede017f9d140152d92ec557cb30204d10d7285fc802ddd,0x50000,0x50000,0,True,1290,840.0,194,2,0.002380952380952381,0.004475385637624032,15043.0,16681.0,0.11164597793456486
+pilot-energy-1,pilot-energy-1-cooled-003-20261116T152838Z,VALID,6.12.105-preempt-v2+,12.833821738082506,12.821154343873518,12.8374552125,0.007434300061620776,15479.10641748366,114.92,62.25,8246,0x0,preempt,fde481e0f29b8dca8dede017f9d140152d92ec557cb30204d10d7285fc802ddd,0x50000,0x50000,0,True,1257,848,190,2,0.0023584905660377358,0.006121151162453612,15043,16681,0.11156590971000277
```

First differences in `pilot-energy-1-energy-summary.md`:

```diff
--- reference
+++ regenerated
@@ -3 +3 @@
-Rule: paper/energy-rule.md (AGREED 2026-10-29). Script: analysis/energy.py (written before the data).
+Rule: paper/energy-rule.md (AGREED 2026-10-29; gate 4 and the clear-start condition added 2026-11-17 as deviation D3). Script: analysis/energy.py.
@@ -5 +5 @@
-Runs: 3; VALID with D2 telemetry: 3.
+Runs: 3; usable (VALID, D2 telemetry, throttled_before 0x0): 0.
@@ -7,5 +7,5 @@
-| run | status | kernel | sys W mean | p1 W | p2 W | VBUS mA median | min mA gap | step % | pack share (sample median) | pack_power_share (ratio of means) | max C |
-|---|---|---|---|---|---|---|---|---|---|---|---|
-| pilot-energy-1-cooled-001-20261116T143832Z | VALID | preempt | 12.8 | 12.64 | 12.97 | 840 | 2 | 0.238 % | 0.534 % | 0.783 % | 62.25 |
```

## Tests

| test | exit | last line |
|---|---|---|
| `analysis/test_e2_compare.py` | 0 | FAILURES: 0 |
| `analysis/test_e4_compare.py` | 0 | FAILURES: 0 |
| `analysis/test_e5a_compare.py` | 0 | FAILURES: 0 |
| `analysis/test_energy.py` | 0 | FAILURES: 0 |
| `analysis/test_iomix_check.py` | 0 | FAILURES: 0 |
| `analysis/test_kconfig_diff.py` | 0 | PASS |
| `analysis/test_laptop_checksums.py` | 0 | all passed |
| `analysis/test_x86_compare.py` | 0 | FAILURES: 0 |
| `harness/tests/test_clear_flags.py` | 0 | FAILURES: 0 |
| `harness/tests/test_e4.py` | 0 | FAILURES: 0 |
| `harness/tests/test_e4_sequence.py` | 0 | FAILURES: 0 |
| `harness/tests/test_e5a.py` | 0 | FAILURES: 0 |
| `harness/tests/test_handshake.py` | 0 | ALL CAMPAIGN HANDSHAKE TESTS PASSED |
| `harness/tests/test-e4-scripts.sh` | 0 | FAILURES: 0 |
| `harness/tests/test-e5a-scripts.sh` | 0 | FAILURES: 0 |
| `harness/tests/test-step5.sh` | 0 | ALL STEP-5 TESTS PASSED |
| `harness/tests/test-watchdog-pmic.sh` | 0 | FAILURES: 0 |

## Figures

`analysis/figures.py` exit 0, 1083 s.
Plotted values (each figure's CSV) compared with the figures built from the private
repository:

| CSV | result |
|---|---|
| `drift-primary.csv` | identical |
| `e2-tail-kernel.csv` | identical |
| `e2-tail-la.csv` | identical |
| `e2-tail-loop.csv` | identical |
| `e3-variants.csv` | identical |
| `e4-clock.csv` | identical |
| `e5a-tail-kernel-cpu3.csv` | identical |
| `e5a-tail-kernel.csv` | identical |
| `e5a-tail-la.csv` | identical |
| `e5a-tail-loop.csv` | identical |
| `energy-pmic.csv` | identical |
| `per-run-primary.csv` | identical |
| `tail-kernel.csv` | identical |
| `tail-la.csv` | identical |
| `tail-loop.csv` | identical |
| `thermal-timeline.csv` | identical |

## The five differences

Added by hand on 2026-12-08, after the run above. The dates are the commit dates in the
author's private history.

| File | Committed | Later script change | What differs |
|---|---|---|---|
| `pilot-energy-1-energy-runs.csv` | 2026-11-16 | `analysis/energy.py`, 2026-11-17 (deviation D3) and 2026-11-19 (D4) | The current script adds three columns (`throttled_before`, `throttled_after`, `uv_now_samples`). No value in the committed columns changes. |
| `pilot-energy-1-energy-summary.md` | 2026-11-16 | as above | The current script applies D3, which needs clear throttle flags at the start of a run. This pilot ran before D3 and its flags read `0x50000`, so the current script counts 0 usable runs and exits with code 3. The committed summary applies the rule as it stood when the pilot ran. |
| `iomix-check-20261119T1357.csv` | 2026-11-19 | `analysis/iomix_check.py`, 2026-11-24 and 2026-11-26 | The current script adds six columns (`transports`, `window_s`, `netrx_per_s`, `loop_cycles`, `sink_msgs`, `delivered_frac`). No value in the committed columns changes. |
| `e3-pilot-20261125T1845.md` | 2026-11-26 00:45 | `analysis/iomix_check.py`, 2026-11-26 00:48 (deviation E3-D1) | The current script adds the E3-D1 "Method env" section and its verdict. |
| `e3-part2-20261126T0634.md` | 2026-11-26 | none | The file repeats its command line. The committed copy was written on Windows (`data\raw\...`), this check ran on Linux (`data/raw/...`). No other line differs. |

Check: for each of these four commands, the version of `analysis/` and `harness/` that wrote the
committed file was taken from the private history and run with Windows Python 3.12 on this
release's redacted raw data, in a scratch tree. All eight outputs of those commands (the CSV and
the Markdown file of each) are identical to the committed files after CRLF -> LF.

## Later change to the raw data

On 2026-12-08, after these checks, a place name was redacted in three more raw files: the
`block.json` of `pilot-energy-1` and two UPS HAT notes (`docs/REDACTION.md`). No command above
reads these free-text notes. `analysis/energy.py pilot pilot-energy-1`, the one command that
reads that block, was run again on the changed data: same exit code (3) and byte-identical
outputs.
