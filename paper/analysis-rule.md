# Analysis rule (simple pre-registered version)

Status: **AGREED 2026-10-21** (user, in chat). First committed as PROPOSED at 20:33 IST (commit
0825fa7), written while the baseline (`baseline-rt-cooled-1`, started
20:18) was still running and before any of its results were looked at. The partner's full
pre-registered analysis plan was not ready; this rule stands in for it and is not changed after the
baseline or campaign data have been seen. Any later change is reported as a deviation.

Honest note: the thresholds below were chosen after seeing the run-to-run spread of three cooled
*pilot* runs (coefficient of variation 0.7-1.5 % for the primary metrics, `analysis/baseline.py`),
not after seeing any baseline or campaign data.

## Primary metrics (one per measurement layer)

1. Kernel layer: cyclictest **p99.99** latency (all CPUs pooled), µs.
2. Application layer: ROS 2 loop **wake latency p99.9**, µs (Pi clock).
3. Hardware layer: logic-analyser **absolute period jitter p99.9**, µs.

Worst-case values (maxima) are reported in full (per-run maxima, maximum over all runs, CCDFs) but
are not used for pass/fail decisions: a maximum is one sample and is too noisy to gate on.
Everything else (p99, publish-to-subscribe latency, message loss, throughput, thermal, energy) is
reported descriptively.

## 1. Baseline gate (before the campaign)

Using the VALID runs of `baseline-rt-cooled-1` (20 runs):

- **Pass** if, for each of the three primary metrics, the run-to-run coefficient of variation is
  **at most 10 %**.
- **Fail** otherwise: the campaign does not start; the noise is investigated and reported (more
  runs or a method change), as the proposal requires.

## 2. Comparing two configurations (campaign)

For each primary metric, each configuration (kernel x thermal condition) gives 20 per-run values.
A difference between two configurations counts as **a real difference** only if both hold:

- the bootstrap 95 % confidence intervals of the two medians do **not overlap**
  (seeded bootstrap, 10,000 resamples, `analysis/baseline.py` method), and
- the medians differ by **at least 10 %** of the RT-cooled baseline median of that metric
  (smallest difference of interest).

Otherwise the result is reported as **no detectable difference**, with both intervals shown.

## 3. Questions this rule answers

- RQ1: rank the three kernels within each thermal condition with rule 2.
- RQ3: compare cooled vs throttled within each kernel with rule 2; "the ranking holds" if the
  pairwise outcomes of RQ1 are the same in both conditions.
- RQ2: throughput (stress-ng bogo-ops/s) and energy are reported with the same intervals; rule 2
  is applied to throughput as well.

## Limits

- Non-overlap of 95 % intervals is a conservative test, so small real differences may be called
  "no detectable difference". With about 3 kernels x 2 conditions x 3 metrics, several comparisons
  are made; no further multiple-comparison correction is applied, and the paper says so.
- Runs are kept in the order they ran; drift over the campaign is checked with a plot of each
  primary metric against run time, and any visible drift is reported.
