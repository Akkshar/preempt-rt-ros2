# x86 run summary: dryrun-now-x86-20261121T201318

Script: `analysis/x86_run_summary.py`. Descriptive only.

- STATUS: VALID
- kernel 6.12.105-rt-v2 (#1 SMP PREEMPT_RT Thu Oct  8 20:41:14 UTC 2026); cmdline parity tokens present: True
- thp_enabled=absent, i915_loaded=0, compact_unevictable_allowed=0, rcu_normal=1
- params: PHASE_DURATION_S=60, START_TEMP_MAX_C=80, ABORT_TEMP_C=99 (PROPOSED); start temp 51.0 C, cooldown wait 0 s; logged-in users 2
- AC at start/end: 1/1; battery 100 %, charge limit 100; online CPUs 20; no_turbo=0

## Thermal and power

- watchdog samples: 322
- phase 1: 98 samples; pkg temp median 95.0 C, max 96.0 C, >= 95 C in 57.1 % of samples; mean CPU clock median 3204 MHz (min 3060, max 3625); pkg 72.4 W; psys 0.3 W
- phase 2: 97 samples; pkg temp median 95.0 C, max 97.0 C, >= 95 C in 52.6 % of samples; mean CPU clock median 3263 MHz (min 2968, max 3378); pkg 72.6 W; psys 0.3 W
- before phase 1: 114 samples; pkg temp median 51.0 C, max 91.0 C, >= 95 C in 0.0 % of samples; mean CPU clock median 1233 MHz (min 692, max 3618); pkg 8.3 W; psys 0.3 W
- thermal throttle counters: core total 0 -> 86256, package 0 -> 21242
- watchdog events: none

## cyclictest (phase 1)

- ct_samples: 1199633
- ct_overflows: 0
- ct_max_us: 17
- ct_max_per_cpu_us: 9 12 15 8 11 17 14 9 7 11 10 8 15 12 11 17 13 13 14 14
- ct_p99_us: 5
- ct_p99.9_us: 7
- ct_p99.99_us: 10

## ROS 2 control loop (phase 2)

- ros_cycles: 60000
- ros_received: 60000
- ros_lost: 0
- ros_wake_us_n: 55000
- ros_wake_us_min: 3.277
- ros_wake_us_median: 4.782
- ros_wake_us_max: 23.783
- ros_wake_us_std: 1.0087626049633103
- ros_wake_us_p99: 8.567
- ros_wake_us_p99.9: 11.136
- ros_wake_us_p99.99: 18.666
- ros_absjitter_us_n: 54999
- ros_absjitter_us_min: 0.0
- ros_absjitter_us_median: 0.47100000000000364
- ros_absjitter_us_max: 18.92100000000005
- ros_absjitter_us_std: 0.9902494702609391
- ros_absjitter_us_p99: 4.182999999999993
- ros_absjitter_us_p99.9: 7.451000000000022
- ros_absjitter_us_p99.99: 14.149000000000001
- ros_period_std_us: 1.2984612375960833
- ros_pubsub_us_n: 55000
- ros_pubsub_us_min: 26.236
- ros_pubsub_us_median: 41.36
- ros_pubsub_us_max: 143.313
- ros_pubsub_us_std: 8.152315512678092
- ros_pubsub_us_p99: 67.385
- ros_pubsub_us_p99.9: 96.658
- ros_pubsub_us_p99.99: 111.028

## stress-ng phase 1

- bogo_s_cpu_1: 19939.25
- bogo_s_vm_1: 75113.23
- bogo_s_iomix_1: 434.99

## stress-ng phase 2

- bogo_s_cpu_2: 19310.27
- bogo_s_vm_2: 65449.72
- bogo_s_iomix_2: 410.61
