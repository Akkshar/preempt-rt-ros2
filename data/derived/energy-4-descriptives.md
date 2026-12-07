# energy-4 descriptives (D4, PMIC rail power)

Source: `data/derived/energy-4-energy-runs.csv` (counted runs only). Script: `analysis/energy4_descriptives.py`.

Counted runs: 30. Status: ['VALID']. throttled_before: ['0x0']; throttled_after: ['0x0']; under-voltage-now samples: 0.
PMIC coverage min 1.000; rail step max 0.303 %; EXT5V min over measured windows 5.093 V; SoC temp max 64.45 C.

| kernel | n | rail W mean (median, range) | phase 1 W (median) | phase 2 W (median) | cpu bogo-ops/s p1 (median) | J per cpu bogo-op p1 (median) | PMIC samples per run (range) | temp max C (range) |
|---|---|---|---|---|---|---|---|---|
| voluntary | 10 | 6.949 (6.899-6.986) | 6.853 | 7.048 | 115.2 | 0.05949 | 1306-1344 | 60.05-64.45 |
| preempt | 10 | 6.929 (6.869-6.961) | 6.845 | 7.014 | 115.2 | 0.05929 | 1226-1262 | 60.05-62.25 |
| rt | 10 | 6.944 (6.872-6.974) | 6.878 | 7.013 | 118.3 | 0.05793 | 1898-1914 | 59.50-64.45 |
