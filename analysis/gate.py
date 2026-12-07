#!/usr/bin/env python3
"""Baseline gate, exactly as agreed in paper/analysis-rule.md (section 1). Standard library only.

    python3 analysis/gate.py baseline-rt-cooled-1        # exit 0 = PASS, 1 = FAIL

PASS if the block has at least MIN_RUNS VALID runs and, for each of the three primary metrics,
every VALID run gives a numeric value and the run-to-run coefficient of variation is <= 10 %.
Writes data/derived/<block>-gate.txt with the numbers behind the verdict.
"""
from __future__ import annotations

import argparse
import statistics
import sys
from pathlib import Path

import derive

REPO = Path(__file__).resolve().parent.parent
RAW = REPO / "data" / "raw"
DERIVED = REPO / "data" / "derived"

PRIMARY = ["ct_p99.99_us", "ros_wake_us_p99.9", "la_absjitter_us_p99.9"]  # analysis-rule.md
CV_MAX = 0.10
MIN_RUNS = 20


def main(argv: list[str]) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("block")
    ap.add_argument("--min-runs", type=int, default=MIN_RUNS, help="only for testing the script")
    a = ap.parse_args(argv)
    runs = [derive.summarise_run(d) for d in sorted(p for p in (RAW / a.block).iterdir() if p.is_dir())]
    valid = [r for r in runs if r["status"] == "VALID"]
    lines = [f"block {a.block}: {len(runs)} runs, {len(valid)} VALID (rule: >= {a.min_runs})"]
    ok = len(valid) >= a.min_runs
    for m in PRIMARY:
        vals = [r.get(m) for r in valid]
        nums = [float(v) for v in vals if isinstance(v, (int, float)) and not isinstance(v, bool)]
        if len(nums) != len(vals) or len(nums) < 2:
            lines.append(f"{m}: {len(nums)} numeric of {len(vals)} -> FAIL (every VALID run needs a numeric value, and at least 2 are needed)")
            ok = False
            continue
        mean = statistics.fmean(nums)
        cv = statistics.stdev(nums) / mean
        verdict = "ok" if cv <= CV_MAX else "FAIL"
        ok = ok and cv <= CV_MAX
        lines.append(f"{m}: n={len(nums)} mean={mean:.3f} sd={statistics.stdev(nums):.3f} "
                     f"CV={cv * 100:.2f} % (max {CV_MAX * 100:.0f} %) -> {verdict}")
    lines.append(f"GATE: {'PASS' if ok else 'FAIL'}")
    text = "\n".join(lines) + "\n"
    print(text, end="")
    DERIVED.mkdir(parents=True, exist_ok=True)
    (DERIVED / f"{a.block}-gate.txt").write_text(text)
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
