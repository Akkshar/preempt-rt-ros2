#!/usr/bin/env python3
"""Run-to-run noise of one or more blocks (Phase C baseline). Standard library only.

    python3 analysis/baseline.py baseline-rt-cooled-1
    python3 analysis/baseline.py blockA blockB --out name   # pooled

For each metric: number of VALID runs, median, min, max, interquartile range (nearest-rank
quartiles, as everywhere in rtstats), coefficient of variation, and a seeded bootstrap 95 %
confidence interval of the median. Writes data/derived/<name>-noise.csv.

Deliberately no pass/fail threshold: the gate ("baseline variance smaller than the expected
effect") is applied with the criteria of the pre-registered analysis plan, not chosen here.
Values that rtstats reports as strings (e.g. ">=1000" for a cyclictest percentile in the
histogram overflow) are not numbers; they are counted per metric, never estimated.
"""
from __future__ import annotations

import argparse
import csv
import random
import statistics
import sys
from pathlib import Path

import derive
import rtstats

REPO = Path(__file__).resolve().parent.parent
RAW = REPO / "data" / "raw"
DERIVED = REPO / "data" / "derived"

METRICS = [
    # kernel layer (cyclictest, all CPUs pooled)
    "ct_p99_us", "ct_p99.9_us", "ct_p99.99_us", "ct_max_us", "ct_overflows",
    # application layer (ROS 2 loop, Pi clock)
    "ros_wake_us_p99", "ros_wake_us_p99.9", "ros_wake_us_p99.99", "ros_wake_us_max",
    "ros_absjitter_us_p99.9", "ros_absjitter_us_max",
    "ros_pubsub_us_p99", "ros_pubsub_us_p99.9", "ros_lost",
    # hardware layer (logic analyser)
    "la_absjitter_us_p99.9", "la_absjitter_us_p99.99", "la_absjitter_us_max",
    # thermal context
    "temp_max_C", "arm_mhz_last120s_median", "fan_rpm_median",
]
BOOT_N = 10_000
BOOT_SEED = 20261021


def number(v: object) -> float | None:
    if isinstance(v, bool) or v is None or v == "":
        return None
    if isinstance(v, (int, float)):
        return float(v)
    try:
        return float(str(v))
    except ValueError:
        return None


def boot_median_ci(xs: list[float], rng: random.Random) -> tuple[float, float]:
    meds = sorted(statistics.median(rng.choices(xs, k=len(xs))) for _ in range(BOOT_N))
    return rtstats.quantile_sorted(meds, 0.025), rtstats.quantile_sorted(meds, 0.975)


def describe(name: str, vals: list[object], rng: random.Random) -> dict[str, object]:
    xs = sorted(x for x in (number(v) for v in vals) if x is not None)
    row: dict[str, object] = {"metric": name, "n": len(xs),
                              "non_numeric": sum(1 for v in vals if v not in ("", None) and number(v) is None)}
    if not xs:
        return row
    mean = statistics.fmean(xs)
    row.update({
        "median": statistics.median(xs), "min": xs[0], "max": xs[-1],
        "q25": rtstats.quantile_sorted(xs, 0.25), "q75": rtstats.quantile_sorted(xs, 0.75),
        "cv": (statistics.stdev(xs) / mean) if len(xs) > 1 and mean else None,
    })
    if len(xs) >= 3:
        row["median_ci95_lo"], row["median_ci95_hi"] = boot_median_ci(xs, rng)
    return row


def main(argv: list[str]) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("blocks", nargs="+")
    ap.add_argument("--out", help="output name (default: the block name, or 'pooled')")
    a = ap.parse_args(argv)
    runs = []
    for b in a.blocks:
        for d in sorted(p for p in (RAW / b).iterdir() if p.is_dir()):
            runs.append(derive.summarise_run(d))
    valid = [r for r in runs if r["status"] == "VALID"]
    print(f"{len(runs)} runs, {len(valid)} VALID "
          f"({', '.join(sorted({r['status'] for r in runs if r['status'] != 'VALID'})) or 'none other'})")
    rng = random.Random(BOOT_SEED)
    rows = [describe(m, [r.get(m) for r in valid], rng) for m in METRICS]
    name = a.out or (a.blocks[0] if len(a.blocks) == 1 else "pooled")
    DERIVED.mkdir(parents=True, exist_ok=True)
    out = DERIVED / f"{name}-noise.csv"
    cols = ["metric", "n", "non_numeric", "median", "q25", "q75", "min", "max", "cv",
            "median_ci95_lo", "median_ci95_hi"]
    with out.open("w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=cols)
        w.writeheader()
        w.writerows(rows)
    def fmt(v: object) -> str:
        if v is None:
            return ""
        if isinstance(v, float):
            return f"{v:.0f}" if abs(v) >= 1000 else f"{v:.3g}"
        return str(v)
    print(f"{'metric':26s} {'n':>3s} {'median':>9s} {'IQR':>17s} {'min-max':>17s} {'CV':>6s} {'median 95% CI':>19s}")
    for r in rows:
        if not r.get("n"):
            print(f"{r['metric']:26s} {0:3d}  (no numeric values; non-numeric: {r['non_numeric']})")
            continue
        ci = f"{fmt(r.get('median_ci95_lo'))}-{fmt(r.get('median_ci95_hi'))}" if "median_ci95_lo" in r else ""
        print(f"{r['metric']:26s} {r['n']:3d} {fmt(r['median']):>9s} {fmt(r['q25'])+'-'+fmt(r['q75']):>17s} "
              f"{fmt(r['min'])+'-'+fmt(r['max']):>17s} {fmt(r.get('cv')):>6s} {ci:>19s}")
    print(f"-> {out}")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
