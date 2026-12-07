#!/usr/bin/env python3
"""E2 rule (paper/e2-patch-rule.md): K66 (pre-merge out-of-tree PREEMPT_RT patch, 6.6.78) against
K612 (merged model, 6.12.105-rt-v2+), same board, within each thermal condition. Standard library.

    python3 analysis/derive.py                  # all blocks -> data/derived/runs.csv
    python3 analysis/e2_compare.py [--runs data/derived/runs.csv]

Runs: VALID rows of blocks named e2-<k612|k66>-<cooled|throttled>-<n> (pilot blocks are named
e2-pilot-* and never counted). The kernel arm comes from the run's own manifest (uname -r); a block
whose name disagrees with its runs' kernel or condition is reported and its runs are not counted.

Decision, per condition and primary metric (analysis-rule.md rule 2, unchanged): K66 and K612
differ only if the seeded bootstrap 95 % CIs of their medians do not overlap and the medians differ
by at least 10 % of the campaign's RT-cooled baseline median (baseline-rt-cooled-1; 8.70 / 7.31 /
8.70 us, checked below). Throughput gets the same rule (descriptive question, as RQ2). Maxima,
clock, temperature and message loss are descriptive.

Writes data/derived/e2-pairs.csv and e2-summary.md.
"""
from __future__ import annotations

import argparse
import csv
import statistics
import sys
from pathlib import Path

from compare import LABEL, MAXIMA, PRIMARY, SMALLEST_FRACTION, THROUGHPUT, outcome, summarise, values

REPO = Path(__file__).resolve().parent.parent
DERIVED = REPO / "data" / "derived"
K612 = "6.12.105-rt-v2+"
K66_PREFIX = "6.6.78-rt51"
ARMS = ["k612", "k66"]
CONDITIONS = ["cooled", "throttled"]
BASE_BLOCK = "baseline-rt-cooled-1"
# The rule's thresholds (10 % of the baseline medians 87.0 / 73.065 / 87.0 us). Corrected
# 2026-11-30 before any E2 comparison output existed: the check first compared the baseline
# *median* with these threshold values and so refused the real data (and the synthetic test had
# the same mistake built in). The thresholds used below were always SMALLEST_FRACTION x median.
EXPECTED_THRESHOLD = {"ct_p99.99_us": 8.70, "ros_wake_us_p99.9": 7.31, "la_absjitter_us_p99.9": 8.70}
DESCRIPTIVE = ["arm_mhz_last120s_median", "temp_max_C", "ros_lost"]


def arm_of_kernel(kernel: str) -> str | None:
    if kernel == K612:
        return "k612"
    if kernel.startswith(K66_PREFIX):
        return "k66"
    return None


def block_cfg(block: str) -> tuple[str, str] | None:
    """('k612'|'k66', condition) for counted E2 blocks, else None."""
    p = block.split("-")
    if len(p) == 4 and p[0] == "e2" and p[1] in ARMS and p[2] in CONDITIONS and p[3].isdigit():
        return p[1], p[2]
    return None


def group(rows: list[dict[str, str]]) -> tuple[dict[tuple[str, str], list[dict[str, str]]], list[str]]:
    groups = {(a, c): [] for a in ARMS for c in CONDITIONS}
    problems: list[str] = []
    for r in rows:
        cfg = block_cfg(r["block"])
        if cfg is None or r["status"] != "VALID":
            continue
        arm, cond = arm_of_kernel(r.get("kernel", "")), r.get("condition", "")
        if (arm, cond) != cfg:
            problems.append(f"{r['block']}/{r['run_id']}: name says {cfg}, manifest says ({arm}, {cond}); not counted")
            continue
        groups[cfg].append(r)
    return groups, problems


def interpret(primary_outcomes: dict[tuple[str, str], str]) -> str:
    """primary_outcomes: (condition, metric) -> outcome text for every condition and metric."""
    if all(o == "no detectable difference" for o in primary_outcomes.values()):
        return ("No detectable difference on all three primary metrics in both conditions: on this board, "
                "the merged model (6.12) and the pre-merge patch (6.6) give tails alike within the "
                "stated confounds (kernel version, vendor-tree and configuration differences).")
    if any(o == "not computable" for o in primary_outcomes.values()):
        return "Not all comparisons are computable (fewer than 3 VALID runs in a cell); no verdict."
    diffs = [f"{c} {LABEL[m]}: {o.replace('A better', 'K612 lower').replace('B better', 'K66 lower')}"
             for (c, m), o in primary_outcomes.items() if o != "no detectable difference"]
    return ("A difference on at least one primary metric (" + "; ".join(diffs) + "). It is reported "
            "with its size and not attributed to the merge alone (kernel version and configuration "
            "are confounded).")


def main(argv: list[str]) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--runs", type=Path, default=DERIVED / "runs.csv")
    ap.add_argument("--out", type=Path, default=DERIVED)
    a = ap.parse_args(argv)
    rows = list(csv.DictReader(a.runs.open()))
    base = [r for r in rows if r["block"] == BASE_BLOCK and r["status"] == "VALID"]
    base_med = {m: statistics.median(values(base, m)[0]) for m in PRIMARY + THROUGHPUT if values(base, m)[0]}
    for m, want in EXPECTED_THRESHOLD.items():
        if m not in base_med or round(SMALLEST_FRACTION * base_med[m], 2) != want:
            print(f"baseline check failed for {m}: median {base_med.get(m)}, threshold "
                  f"{None if m not in base_med else SMALLEST_FRACTION * base_med[m]} (expected {want})", file=sys.stderr)
            return 2
    groups, problems = group(rows)

    pairs, prim = [], {}
    for c in CONDITIONS:
        for m in PRIMARY + THROUGHPUT:
            sa, sb = summarise(groups[("k612", c)], m), summarise(groups[("k66", c)], m)
            thr = SMALLEST_FRACTION * base_med[m] if m in base_med else float("nan")
            text, overlap, diff = outcome(sa, sb, thr, m in PRIMARY)
            if m in PRIMARY:
                prim[(c, m)] = text
            pairs.append({"condition": c, "metric": m, "role": "primary" if m in PRIMARY else "throughput",
                          "k612_median": sa.get("median"), "k612_ci": f"{sa.get('ci_lo')}-{sa.get('ci_hi')}",
                          "k66_median": sb.get("median"), "k66_ci": f"{sb.get('ci_lo')}-{sb.get('ci_hi')}",
                          "k66_minus_k612": diff, "threshold": thr, "cis_overlap": overlap,
                          "outcome": text.replace("A better", "K612 better").replace("B better", "K66 better"),
                          "n_k612": sa.get("n"), "n_k66": sb.get("n")})
    a.out.mkdir(parents=True, exist_ok=True)
    with (a.out / "e2-pairs.csv").open("w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=list(pairs[0]))
        w.writeheader()
        w.writerows(pairs)

    def fmt(x: object) -> str:
        return f"{x:.2f}" if isinstance(x, float) else str(x)

    md = ["# E2 summary (generated by analysis/e2_compare.py; rule: paper/e2-patch-rule.md)", "",
          "VALID runs: " + ", ".join(f"{arm}-{c} {len(groups[(arm, c)])}" for c in CONDITIONS for arm in ARMS), ""]
    if problems:
        md += ["Not counted (name and manifest disagree):", ""] + [f"- {p}" for p in problems] + [""]
    md += ["| condition | metric | K612 median [95 % CI] | K66 median [95 % CI] | K66 - K612 | threshold | outcome |",
           "|---|---|---|---|---|---|---|"]
    for p in pairs:
        md.append(f"| {p['condition']} | {LABEL[p['metric']]} | {fmt(p['k612_median'])} [{p['k612_ci']}] | "
                  f"{fmt(p['k66_median'])} [{p['k66_ci']}] | {fmt(p['k66_minus_k612'])} | {fmt(p['threshold'])} | {p['outcome']} |")
    md += ["", "## Verdict (primary metrics, fixed interpretation)", "", interpret(prim), "",
           "## Descriptive (no decision)", "", "| condition | measure | K612 median (min-max) | K66 median (min-max) |",
           "|---|---|---|---|"]
    for c in CONDITIONS:
        for m in MAXIMA + DESCRIPTIVE:
            cell = []
            for arm in ARMS:
                xs = values(groups[(arm, c)], m)[0]
                cell.append(f"{statistics.median(xs):.2f} ({min(xs):.2f}-{max(xs):.2f})" if xs else "n/a")
            md.append(f"| {c} | {LABEL.get(m, m)} | {cell[0]} | {cell[1]} |")
    if min(len(groups[(arm, "throttled")]) for arm in ARMS) < 20:
        md += ["", "Throttled cells have fewer than 20 runs (the rule's reduced option): intervals are wider than the campaign's."]
    (a.out / "e2-summary.md").write_text("\n".join(md) + "\n")
    print("\n".join(md))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
