#!/usr/bin/env python3
"""Rule 2 of paper/analysis-rule.md (AGREED 2026-10-21) applied to the campaign. Standard library only.

    python3 analysis/derive.py baseline-rt-cooled-1 campaign-...   # first: data/derived/runs.csv
    python3 analysis/fan_levels.py                                # for the fan sensitivity check
    python3 analysis/compare.py

A configuration is kernel x thermal condition; its runs are the VALID runs of both halves
(campaign-<kernel>-<condition>-a and -b). For each metric, a difference between two
configurations counts as real only if (1) the seeded bootstrap 95 % CIs of the two medians do not
overlap (10,000 resamples, baseline.py method) and (2) the medians differ by at least 10 % of the
RT-cooled baseline median of that metric (baseline-rt-cooled-1, VALID runs). Otherwise: "no
detectable difference".

Questions (analysis-rule.md section 3): RQ1 = kernel pairs within each condition; RQ3 = cooled vs
throttled within each kernel, and "the ranking holds" if the RQ1 outcomes are the same in both
conditions; RQ2 = throughput (stress-ng bogo-ops/s, real time) with the same rule. Maxima are
reported in full and never gated. Not part of the rule, reported separately: a sensitivity check
that repeats the cooled RQ1 comparisons without the cooled runs at the high fan level
(harness/README.md observation O1).

Writes data/derived/compare-configs.csv, compare-pairs.csv, compare-summary.md.
"""
from __future__ import annotations

import csv
import random
import statistics
import sys
from itertools import combinations
from pathlib import Path

import rtstats
from baseline import BOOT_SEED, boot_median_ci, number

REPO = Path(__file__).resolve().parent.parent
RAW = REPO / "data" / "raw"
DERIVED = REPO / "data" / "derived"
KERNELS = ["voluntary", "preempt", "rt"]          # least to most preemptible
CONDITIONS = ["cooled", "throttled"]
PRIMARY = ["ct_p99.99_us", "ros_wake_us_p99.9", "la_absjitter_us_p99.9"]   # lower is better
THROUGHPUT = [f"bogo_s_{s}_{p}" for p in ("p1", "p2") for s in ("cpu", "vm", "iomix")]  # higher is better
MAXIMA = ["ct_max_us", "ros_wake_us_max", "la_absjitter_us_max"]
LABEL = {"ct_p99.99_us": "cyclictest p99.99 (us)", "ros_wake_us_p99.9": "ROS 2 wake p99.9 (us)",
         "la_absjitter_us_p99.9": "analyser abs jitter p99.9 (us)",
         "ct_max_us": "cyclictest max (us)", "ros_wake_us_max": "ROS 2 wake max (us)",
         "la_absjitter_us_max": "analyser abs jitter max (us)"}
for _m in THROUGHPUT:
    _s, _p = _m.split("_")[2:4]
    LABEL[_m] = f"{_s} bogo-ops/s phase {_p[1]}"
SMALLEST_FRACTION = 0.10
FAN_SPLIT_SHARE = 0.5


def config_of(block: str) -> tuple[str, str] | None:
    parts = block.split("-")
    if len(parts) == 4 and parts[0] == "campaign" and parts[1] in KERNELS and parts[2] in CONDITIONS:
        return parts[1], parts[2]
    return None


def values(rows: list[dict[str, str]], metric: str) -> tuple[list[float], int]:
    xs = [number(r.get(metric)) for r in rows]
    non_numeric = sum(1 for r, x in zip(rows, xs) if x is None and r.get(metric) not in ("", None))
    return [x for x in xs if x is not None], non_numeric


def summarise(rows: list[dict[str, str]], metric: str) -> dict[str, object]:
    xs, nn = values(rows, metric)
    out: dict[str, object] = {"n": len(xs), "non_numeric": nn}
    if len(xs) >= 3:
        lo, hi = boot_median_ci(sorted(xs), random.Random(BOOT_SEED))   # same seed per cell: reproducible
        out.update(median=statistics.median(xs), ci_lo=lo, ci_hi=hi, min=min(xs), max=max(xs))
    return out


def outcome(a: dict, b: dict, threshold: float, lower_is_better: bool) -> tuple[str, bool, float]:
    """(outcome text, CIs overlap, B minus A). Outcome names the better configuration."""
    if "median" not in a or "median" not in b:
        return "not computable", True, float("nan")
    overlap = not (a["ci_hi"] < b["ci_lo"] or b["ci_hi"] < a["ci_lo"])
    diff = b["median"] - a["median"]
    if overlap or abs(diff) < threshold:
        return "no detectable difference", overlap, diff
    a_better = (diff > 0) if lower_is_better else (diff < 0)
    return ("A better" if a_better else "B better"), overlap, diff


def main() -> int:
    runs = list(csv.DictReader((DERIVED / "runs.csv").open()))
    valid = [r for r in runs if r["status"] == "VALID"]
    base = [r for r in valid if r["block"] == "baseline-rt-cooled-1"]
    groups: dict[tuple[str, str], list[dict[str, str]]] = {(k, c): [] for k in KERNELS for c in CONDITIONS}
    for r in valid:
        cfg = config_of(r["block"])
        if cfg:
            groups[cfg].append(r)
    fan = {}
    fan_csv = DERIVED / "fan-levels.csv"
    if fan_csv.exists():
        fan = {r["run_id"]: number(r["share_ge_split"]) for r in csv.DictReader(fan_csv.open())}

    metrics = PRIMARY + THROUGHPUT
    base_med = {m: statistics.median(values(base, m)[0]) for m in metrics if values(base, m)[0]}
    cfg_rows, cells = [], {}
    for (k, c), rows in groups.items():
        for m in metrics + MAXIMA:
            s = summarise(rows, m)
            cells[(k, c, m)] = s
            cfg_rows.append({"kernel": k, "condition": c, "metric": m, **s})

    pair_rows = []

    def compare(question: str, ka: str, ca: str, kb: str, cb: str, m: str, tag: str = "",
                cell_a=None, cell_b=None) -> dict:
        a = cell_a or cells[(ka, ca, m)]
        b = cell_b or cells[(kb, cb, m)]
        thr = SMALLEST_FRACTION * base_med[m]
        text, overlap, diff = outcome(a, b, thr, m in PRIMARY)
        row = {"question": question, "check": tag, "metric": m, "A": f"{ka}-{ca}", "B": f"{kb}-{cb}",
               "A_median": a.get("median"), "A_ci": f"{a.get('ci_lo')}-{a.get('ci_hi')}",
               "B_median": b.get("median"), "B_ci": f"{b.get('ci_lo')}-{b.get('ci_hi')}",
               "B_minus_A": diff, "threshold": thr, "cis_overlap": overlap, "outcome": text,
               "n_A": a.get("n"), "n_B": b.get("n")}
        pair_rows.append(row)
        return row

    rq1 = {}
    for c in CONDITIONS:
        for ka, kb in combinations(KERNELS, 2):
            for m in metrics:
                rq1[(c, ka, kb, m)] = compare("RQ1" if m in PRIMARY else "RQ2", ka, c, kb, c, m)["outcome"]
    for k in KERNELS:
        for m in metrics:
            compare("RQ3" if m in PRIMARY else "RQ2", k, "cooled", k, "throttled", m)
    holds = []
    for ka, kb in combinations(KERNELS, 2):
        for m in PRIMARY:
            oc, ot = rq1[("cooled", ka, kb, m)], rq1[("throttled", ka, kb, m)]
            holds.append({"pair": f"{ka} vs {kb}", "metric": m, "cooled": oc, "throttled": ot,
                          "same": oc == ot})

    # Sensitivity (not part of the rule): cooled RQ1 without high-fan-level runs.
    sens = []
    if fan:
        for ka, kb in combinations(KERNELS, 2):
            for m in PRIMARY:
                ra = [r for r in groups[(ka, "cooled")] if (fan.get(r["run_id"]) or 0) < FAN_SPLIT_SHARE]
                rb = [r for r in groups[(kb, "cooled")] if (fan.get(r["run_id"]) or 0) < FAN_SPLIT_SHARE]
                row = compare("sensitivity", ka, "cooled", kb, "cooled", m, tag="low-fan runs only",
                              cell_a=summarise(ra, m), cell_b=summarise(rb, m))
                sens.append({**row, "full_outcome": rq1[("cooled", ka, kb, m)]})

    DERIVED.mkdir(parents=True, exist_ok=True)
    for name, rows in (("compare-configs.csv", cfg_rows), ("compare-pairs.csv", pair_rows)):
        with (DERIVED / name).open("w", newline="") as f:
            w = csv.DictWriter(f, fieldnames=list(rows[0].keys()))
            w.writeheader()
            w.writerows(rows)

    def f(v, nd=1):
        return "" if v is None or v == "" else (f"{v:.{nd}f}" if isinstance(v, float) else str(v))

    def better(row):
        o = row["outcome"]
        return row["A"] if o == "A better" else row["B"] if o == "B better" else "–"

    md = ["# Campaign comparisons (rule 2, paper/analysis-rule.md)", "",
          "Generated by `analysis/compare.py` from `data/derived/runs.csv`; do not edit by hand.", "",
          f"VALID runs per configuration: " + ", ".join(f"{k}-{c} {len(groups[(k, c)])}" for k in KERNELS for c in CONDITIONS)
          + f"; baseline {len(base)}.", "",
          "Threshold (smallest difference of interest) = 10 % of the RT-cooled baseline median: "
          + ", ".join(f"{LABEL[m]} {SMALLEST_FRACTION * base_med[m]:.2f}" for m in PRIMARY) + ".", "",
          "## Medians and 95 % bootstrap CIs (primary metrics)", "",
          "| configuration | " + " | ".join(LABEL[m] for m in PRIMARY) + " |",
          "|---|" + "---|" * len(PRIMARY)]
    for k in KERNELS:
        for c in CONDITIONS:
            md.append(f"| {k}-{c} (n={len(groups[(k, c)])}) | " + " | ".join(
                f"{f(cells[(k, c, m)].get('median'))} [{f(cells[(k, c, m)].get('ci_lo'))}, {f(cells[(k, c, m)].get('ci_hi'))}]"
                for m in PRIMARY) + " |")
    for title, q in (("RQ1: kernels within each condition", "RQ1"), ("RQ3: cooled vs throttled per kernel", "RQ3")):
        md += ["", f"## {title}", "", "| A | B | metric | median A | median B | B−A | CIs overlap | outcome (better) |",
               "|---|---|---|---|---|---|---|---|"]
        for r in pair_rows:
            if r["question"] == q:
                md.append(f"| {r['A']} | {r['B']} | {LABEL[r['metric']]} | {f(r['A_median'])} | {f(r['B_median'])} | "
                          f"{f(r['B_minus_A'])} | {'yes' if r['cis_overlap'] else 'no'} | {r['outcome']} ({better(r)}) |")
    md += ["", "## Does the RQ1 ranking hold under throttling?", "", "| pair | metric | cooled | throttled | same |",
           "|---|---|---|---|---|"]
    for h in holds:
        md.append(f"| {h['pair']} | {LABEL[h['metric']]} | {h['cooled']} | {h['throttled']} | {'yes' if h['same'] else 'NO'} |")
    md += ["", f"Ranking holds in {sum(h['same'] for h in holds)} of {len(holds)} kernel-pair x metric outcomes.", "",
           "## RQ2: throughput (bogo-ops/s, real time; higher is better)", "",
           "| A | B | metric | median A | median B | B−A | threshold | outcome (better) |", "|---|---|---|---|---|---|---|---|"]
    for r in pair_rows:
        if r["question"] == "RQ2":
            md.append(f"| {r['A']} | {r['B']} | {LABEL[r['metric']]} | {f(r['A_median'], 2)} | {f(r['B_median'], 2)} | "
                      f"{f(r['B_minus_A'], 2)} | {f(r['threshold'], 2)} | {r['outcome']} ({better(r)}) |")
    md += ["", "## Maxima (reported in full, never gated)", "",
           "| configuration | " + " | ".join(LABEL[m] for m in MAXIMA) + " |", "|---|" + "---|" * len(MAXIMA)]
    for k in KERNELS:
        for c in CONDITIONS:
            md.append(f"| {k}-{c} | " + " | ".join(
                f"median {f(cells[(k, c, m)].get('median'))}, max {f(cells[(k, c, m)].get('max'))}" for m in MAXIMA) + " |")
    md += ["", "## Runs not counted (kept on disk)", "", "| block | run | status (effective) |", "|---|---|---|"]
    for r in runs:
        if r["status"] != "VALID" and (config_of(r["block"]) or r["block"] == "baseline-rt-cooled-1"):
            md.append(f"| {r['block']} | {r['run_id'].split('-')[-2]} | {r['status']} |")
    md += ["", "## Thermal and integrity context (VALID runs)", "",
           "| configuration | ARM clock, last 120 s (MHz): median of runs [range] | peak SoC (°C) [range] | "
           "pre-heat to first thermal flag (s): median [range] | runs with a cyclictest overflow | ROS 2 messages lost |",
           "|---|---|---|---|---|---|"]
    for k in KERNELS:
        for c in CONDITIONS:
            rows = groups[(k, c)]
            clk, _ = values(rows, "arm_mhz_last120s_median")
            tmax, _ = values(rows, "temp_max_C")
            pre = [number(rtstats.read_env(RAW / r["block"] / r["run_id"] / "manifest.env").get("preheat_s"))
                   for r in rows]
            pre = [p for p in pre if p is not None]
            ovf = sum(1 for r in rows if (number(r.get("ct_overflows")) or 0) > 0)
            lost = sum(int(number(r.get("ros_lost")) or 0) for r in rows)
            md.append(f"| {k}-{c} | {statistics.median(clk):.0f} [{min(clk):.0f}, {max(clk):.0f}] | "
                      f"{min(tmax):.1f}-{max(tmax):.1f} | "
                      + (f"{statistics.median(pre):.0f} [{min(pre):.0f}, {max(pre):.0f}]" if pre else "–")
                      + f" | {ovf} of {len(rows)} | {lost} |")
    if sens:
        md += ["", "## Sensitivity (not part of the rule): cooled RQ1 without high-fan-level runs", "",
               "| A | B | metric | n A / n B | outcome without | outcome with all runs | changed |", "|---|---|---|---|---|---|---|"]
        for s in sens:
            md.append(f"| {s['A']} | {s['B']} | {LABEL[s['metric']]} | {s['n_A']} / {s['n_B']} | {s['outcome']} | "
                      f"{s['full_outcome']} | {'YES' if s['outcome'] != s['full_outcome'] else 'no'} |")
    (DERIVED / "compare-summary.md").write_text("\n".join(md) + "\n", encoding="utf-8")
    print("\n".join(md))
    return 0


if __name__ == "__main__":
    sys.exit(main())
