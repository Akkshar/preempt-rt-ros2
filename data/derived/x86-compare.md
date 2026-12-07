# x86 comparison: x86

Rule: `paper/x86-rule.md` (AGREED 2026-11-22, deviation X1). Script: `analysis/x86_compare.py` (written before any counted run).

Runs found: 30; VALID: 30.


Counted rounds: 10 (1, 2, 3, 4, 5, 6, 7, 8, 9, 10); target 10.

harness_sha256 in counted runs: 700531e5
no_turbo_during_run in counted runs: 1

## Primary (rule: CI excludes 0 and |median| >= 10 % of the x86 PREEMPT_RT median)

### cyclictest p99.99 (us)

Smallest difference of interest: 1.5.

| kernel | n | median | min | max |
|---|---|---|---|---|
| voluntary | 10 | 234 | 192 | 273 |
| preempt | 10 | 184.5 | 121 | 250 |
| rt | 10 | 15 | 14 | 16 |

| pair (A - B) | rounds | median paired diff | 95 % CI | verdict |
|---|---|---|---|---|
| voluntary - preempt | 10 | 48.5 | [3, 98] | preempt better |
| voluntary - rt | 10 | 219.5 | [197, 243.5] | rt better |
| preempt - rt | 10 | 169.5 | [143.5, 205] | rt better |

### ROS 2 wake p99.9 (us)

Smallest difference of interest: 1.131.

| kernel | n | median | min | max |
|---|---|---|---|---|
| voluntary | 10 | 10.563 | 8.528 | 56.241 |
| preempt | 10 | 10.006 | 8.414 | 21.723 |
| rt | 10 | 11.314 | 8.092 | 14.764 |

| pair (A - B) | rounds | median paired diff | 95 % CI | verdict |
|---|---|---|---|---|
| voluntary - preempt | 10 | 0.055 | [-6.299, 16.64] | no detectable difference |
| voluntary - rt | 10 | 1.513 | [-1.401, 15.25] | no detectable difference |
| preempt - rt | 10 | 0.699 | [-4.365, 8.213] | no detectable difference |

## Secondary

### stress-ng cpu bogo-ops/s, phase 1 (10 % of RT median)

Smallest difference of interest: 1364.

| kernel | n | median | min | max |
|---|---|---|---|---|
| voluntary | 10 | 13715 | 13668 | 13801 |
| preempt | 10 | 13711 | 13663 | 13772 |
| rt | 10 | 13638 | 13592 | 13699 |

| pair (A - B) | rounds | median paired diff | 95 % CI | verdict |
|---|---|---|---|---|
| voluntary - preempt | 10 | 21.88 | [-45.5, 50.48] | no detectable difference |
| voluntary - rt | 10 | 72.65 | [53.02, 118.9] | no detectable difference |
| preempt - rt | 10 | 50.66 | [28.92, 113.2] | no detectable difference |

### stress-ng vm bogo-ops/s, phase 1 (10 % of RT median)

Smallest difference of interest: 4773.

| kernel | n | median | min | max |
|---|---|---|---|---|
| voluntary | 10 | 45940 | 38605 | 51102 |
| preempt | 10 | 46444 | 39873 | 50603 |
| rt | 10 | 47733 | 43648 | 49649 |

| pair (A - B) | rounds | median paired diff | 95 % CI | verdict |
|---|---|---|---|---|
| voluntary - preempt | 10 | 392.3 | [-5607, 4548] | no detectable difference |
| voluntary - rt | 10 | -1185 | [-5470, 2311] | no detectable difference |
| preempt - rt | 10 | -1286 | [-4791, 4372] | no detectable difference |

### stress-ng iomix bogo-ops/s, phase 1 (10 % of RT median)

Smallest difference of interest: 17.14.

| kernel | n | median | min | max |
|---|---|---|---|---|
| voluntary | 10 | 245.09 | 240.08 | 250.31 |
| preempt | 10 | 247.71 | 242.19 | 253.94 |
| rt | 10 | 171.44 | 171.06 | 171.86 |

| pair (A - B) | rounds | median paired diff | 95 % CI | verdict |
|---|---|---|---|---|
| voluntary - preempt | 10 | -2.985 | [-7.03, 1.12] | no detectable difference |
| voluntary - rt | 10 | 73.49 | [70.84, 75.13] | real difference (voluntary higher) |
| preempt - rt | 10 | 76.01 | [72.02, 79.84] | real difference (preempt higher) |

### RAPL package power, phase 1, W (3 % of the median)

Smallest difference of interest: 1.011.

| kernel | n | median | min | max |
|---|---|---|---|---|
| voluntary | 10 | 33.722 | 33.577 | 33.862 |
| preempt | 10 | 33.671 | 33.588 | 33.772 |
| rt | 10 | 33.694 | 33.546 | 33.892 |

| pair (A - B) | rounds | median paired diff | 95 % CI | verdict |
|---|---|---|---|---|
| voluntary - preempt | 10 | 0.03468 | [-0.04653, 0.1014] | no detectable difference |
| voluntary - rt | 10 | -0.01371 | [-0.1239, 0.1268] | no detectable difference |
| preempt - rt | 10 | 0.002617 | [-0.08247, 0.03362] | no detectable difference |

### stress-ng cpu bogo-ops/s, phase 2 (10 % of RT median)

Smallest difference of interest: 1332.

| kernel | n | median | min | max |
|---|---|---|---|---|
| voluntary | 10 | 13208 | 13093 | 13443 |
| preempt | 10 | 13136 | 13071 | 13445 |
| rt | 10 | 13320 | 13277 | 13404 |

| pair (A - B) | rounds | median paired diff | 95 % CI | verdict |
|---|---|---|---|---|
| voluntary - preempt | 10 | -1.91 | [-131.1, 221.3] | no detectable difference |
| voluntary - rt | 10 | -97.79 | [-204.5, 21.77] | no detectable difference |
| preempt - rt | 10 | -161.4 | [-234.4, 10.29] | no detectable difference |

### stress-ng vm bogo-ops/s, phase 2 (10 % of RT median)

Smallest difference of interest: 4513.

| kernel | n | median | min | max |
|---|---|---|---|---|
| voluntary | 10 | 42544 | 33785 | 49624 |
| preempt | 10 | 43674 | 40434 | 47964 |
| rt | 10 | 45129 | 42132 | 52393 |

| pair (A - B) | rounds | median paired diff | 95 % CI | verdict |
|---|---|---|---|---|
| voluntary - preempt | 10 | -145 | [-6613, 4728] | no detectable difference |
| voluntary - rt | 10 | -4723 | [-1.055e+04, 6370] | no detectable difference |
| preempt - rt | 10 | -1254 | [-4593, 1165] | no detectable difference |

### stress-ng iomix bogo-ops/s, phase 2 (10 % of RT median)

Smallest difference of interest: 16.9.

| kernel | n | median | min | max |
|---|---|---|---|---|
| voluntary | 10 | 252.96 | 245.37 | 259.9 |
| preempt | 10 | 244.3 | 211.67 | 255.63 |
| rt | 10 | 169.03 | 168 | 170.83 |

| pair (A - B) | rounds | median paired diff | 95 % CI | verdict |
|---|---|---|---|---|
| voluntary - preempt | 10 | 13.35 | [2.395, 26.88] | no detectable difference |
| voluntary - rt | 10 | 84.07 | [79.14, 88.23] | real difference (voluntary higher) |
| preempt - rt | 10 | 75.44 | [56.47, 80.88] | real difference (preempt higher) |

### RAPL package power, phase 2, W (3 % of the median)

Smallest difference of interest: 1.015.

| kernel | n | median | min | max |
|---|---|---|---|---|
| voluntary | 10 | 33.943 | 33.791 | 34.393 |
| preempt | 10 | 33.893 | 33.515 | 34.163 |
| rt | 10 | 33.659 | 33.497 | 33.826 |

| pair (A - B) | rounds | median paired diff | 95 % CI | verdict |
|---|---|---|---|---|
| voluntary - preempt | 10 | 0.1469 | [-0.1453, 0.3631] | no detectable difference |
| voluntary - rt | 10 | 0.2706 | [0.1709, 0.4847] | no detectable difference |
| preempt - rt | 10 | 0.2055 | [0.05306, 0.3588] | no detectable difference |

## Generality check (descriptive): x86 outcome next to the Pi's cooled outcome

| pair | metric | x86 better | Pi cooled better | same |
|---|---|---|---|---|
| voluntary vs preempt | cyclictest p99.99 (us) | preempt | none | no |
| voluntary vs rt | cyclictest p99.99 (us) | rt | rt | yes |
| preempt vs rt | cyclictest p99.99 (us) | rt | rt | yes |
| voluntary vs preempt | ROS 2 wake p99.9 (us) | none | preempt | no |
| voluntary vs rt | ROS 2 wake p99.9 (us) | none | rt | no |
| preempt vs rt | ROS 2 wake p99.9 (us) | none | none | yes |
