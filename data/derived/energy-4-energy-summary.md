# Energy block energy-4

Rule: paper/energy-rule.md (AGREED 2026-10-29; clear-start condition added 2026-11-17 as deviation D3). Script: analysis/energy.py.

Runs: 30 in 10 rounds; counted rounds: 10 (1, 2, 3, 4, 5, 6, 7, 8, 9, 10); target 10.

harness_sha256 seen: dab65867

### Primary: PMIC rail power (D4), mean over measured phases (W)

Median over counted runs 6.9448; SDI (3 %) = 0.2083.

| kernel | n | median | min | max |
|---|---|---|---|---|
| voluntary | 10 | 6.9487 | 6.8986 | 6.9856 |
| preempt | 10 | 6.9292 | 6.8692 | 6.9613 |
| rt | 10 | 6.9442 | 6.8717 | 6.9737 |

| pair (A - B) | rounds | median paired diff | 95 % CI | % of median | verdict |
|---|---|---|---|---|---|
| voluntary - preempt | 10 | 0.01562 | [-0.0132, 0.04669] | 0.225 % | no detectable difference |
| voluntary - rt | 10 | 0.006019 | [-0.01303, 0.0269] | 0.0867 % | no detectable difference |
| preempt - rt | 10 | -0.001136 | [-0.02892, 0.01504] | -0.0164 % | no detectable difference |

### Secondary: energy per unit work, phase 1 (J per cpu bogo-op)

Median over counted runs 0.059121; SDI (3 %) = 0.001774.

| kernel | n | median | min | max |
|---|---|---|---|---|
| voluntary | 10 | 0.059485 | 0.058469 | 0.060317 |
| preempt | 10 | 0.059285 | 0.058595 | 0.060274 |
| rt | 10 | 0.057929 | 0.057327 | 0.059108 |

| pair (A - B) | rounds | median paired diff | 95 % CI | % of median | verdict |
|---|---|---|---|---|---|
| voluntary - preempt | 10 | 0.0004789 | [-0.0003488, 0.0006133] | 0.81 % | no detectable difference |
| voluntary - rt | 10 | 0.001218 | [0.0009095, 0.001702] | 2.06 % | no detectable difference |
| preempt - rt | 10 | 0.00115 | [0.0006156, 0.001779] | 1.94 % | no detectable difference |
