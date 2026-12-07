#!/usr/bin/env python3
"""E4 rule (paper/e4-throttling-rule.md, AGREED 2026-11-29): does the RQ1 kernel ranking hold when
the firmware throttles clearly harder (temp_limit below 70 C, fan stopped)? Standard library.

    python3 analysis/derive.py                     # all blocks -> data/derived/runs.csv
    python3 analysis/e4_compare.py [--runs data/derived/runs.csv] [--limit 60]

Runs: VALID rows of blocks named e4-<limit>-<voluntary|preempt|rt>-<n>. Pilot blocks
(pilot-e4-*) are never counted. A run counts only if its manifest agrees with its block name: the
kernel (uname -r), the throttled condition, and the firmware limit (manifest fw_temp_limit, read
from data/raw/<block>/<run>/manifest.env). Disagreements are reported and the run is not counted.

Decision (analysis-rule.md rule 2, unchanged): two kernels differ on a metric only if the seeded
bootstrap 95 % CIs of their medians do not overlap and the medians differ by at least 10 % of the
RT-cooled baseline median (baseline-rt-cooled-1; thresholds 8.70 / 7.31 / 8.70 us, checked below).

Primary question: the 9 kernel-pair x primary-metric outcomes at the E4 limit. "The ranking holds"
if all 9 equal the campaign's cooled RQ1 outcomes (recomputed here from the same runs.csv with the
same functions as compare.py). For every outcome that differs, the summary says whether that pair
and metric had already changed between cooled and 70 C throttled in the campaign.

Descriptive (no decision): the shift of each primary metric from 70 C to the E4 limit per kernel
(campaign throttled runs; for RT also E2's K612 throttled runs), throughput with rule 2 within E4,
maxima, clock (last-120 s median and measured-phase minimum), peak temperature, time to first
throttle, message loss, and a per-run points file for the metric-against-clock plot.

Writes data/derived/e4-pairs.csv, e4-summary.md and e4-clock-points.csv.
"""
from __future__ import annotations

import argparse
import csv
import statistics
import sys
from itertools import combinations
from pathlib import Path

import rtstats
from compare import (KERNELS, LABEL, MAXIMA, PRIMARY, SMALLEST_FRACTION, THROUGHPUT, config_of, outcome,
                     summarise, values)

REPO = Path(__file__).resolve().parent.parent
RAW = REPO / "data" / "raw"
DERIVED = REPO / "data" / "derived"
BASE_BLOCK = "baseline-rt-cooled-1"
# The rule's thresholds: 10 % of the baseline medians (87.0 / 73.065 / 87.0 us). The first version
# compared the baseline median itself with these values (the same mistake as e2_compare.py);
# corrected 2026-11-30, before any E4 data.
EXPECTED_THRESHOLD = {"ct_p99.99_us": 8.70, "ros_wake_us_p99.9": 7.31, "la_absjitter_us_p99.9": 8.70}
KREL = {k: f"6.12.105-{k}-v2+" for k in KERNELS}
E2_K612_PREFIX = "e2-k612-throttled-"
DESCRIPTIVE = ["arm_mhz_last120s_median", "arm_mhz_meas_min", "temp_max_C", "time_to_first_throttle_s",
               "ros_lost"]
LABEL_D = {"arm_mhz_last120s_median": "ARM clock, last 120 s (MHz)",
           "arm_mhz_meas_min": "ARM clock, measured-phase minimum (MHz)",
           "temp_max_C": "peak SoC (C)", "time_to_first_throttle_s": "time to first throttle (s)",
           "ros_lost": "ROS 2 messages lost"}


def e4_cfg(block: str) -> tuple[int, str] | None:
    """(limit, kernel) for counted E4 blocks, else None (pilot-e4-* never matches)."""
    p = block.split("-")
    if len(p) == 4 and p[0] == "e4" and p[1].isdigit() and p[2] in KERNELS and p[3].isdigit():
        return int(p[1]), p[2]
    return None


def fw_limit(raw: Path, r: dict[str, str]) -> str | None:
    m = raw / r["block"] / r["run_id"] / "manifest.env"
    return rtstats.read_env(m).get("fw_temp_limit") if m.exists() else None


def group_e4(rows: list[dict[str, str]], raw: Path):
    groups: dict[tuple[int, str], list[dict[str, str]]] = {}
    problems: list[str] = []
    for r in rows:
        cfg = e4_cfg(r["block"])
        if cfg is None or r["status"] != "VALID":
            continue
        lim, k = cfg
        why = []
        if r.get("kernel") != KREL[k]:
            why.append(f"kernel {r.get('kernel')}")
        if r.get("condition") != "throttled":
            why.append(f"condition {r.get('condition')}")
        fw = fw_limit(raw, r)
        if fw != str(lim):
            why.append(f"firmware limit {fw}")
        if why:
            problems.append(f"{r['block']}/{r['run_id']}: name says ({k}, throttled, {lim} C), "
                            f"run says {', '.join(why)}; not counted")
            continue
        groups.setdefault((lim, k), []).append(r)
    return groups, problems


def lower(text: str, ka: str, kb: str) -> str:
    return {"A better": f"{ka} lower", "B better": f"{kb} lower"}.get(text, text)


def main(argv: list[str]) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--runs", type=Path, default=DERIVED / "runs.csv")
    ap.add_argument("--raw", type=Path, default=RAW)
    ap.add_argument("--out", type=Path, default=DERIVED)
    ap.add_argument("--limit", type=int, help="the E4 limit to analyse (needed only if runs at several limits exist)")
    a = ap.parse_args(argv)
    rows = list(csv.DictReader(a.runs.open()))
    valid = [r for r in rows if r["status"] == "VALID"]

    base = [r for r in valid if r["block"] == BASE_BLOCK]
    metrics = PRIMARY + THROUGHPUT
    base_med = {m: statistics.median(values(base, m)[0]) for m in metrics if values(base, m)[0]}
    for m, want in EXPECTED_THRESHOLD.items():
        if m not in base_med or round(SMALLEST_FRACTION * base_med[m], 2) != want:
            print(f"baseline check failed for {m}: median {base_med.get(m)} (threshold expected {want})",
                  file=sys.stderr)
            return 2
    thr = {m: SMALLEST_FRACTION * base_med[m] for m in base_med}

    camp: dict[tuple[str, str], list[dict[str, str]]] = {(k, c): [] for k in KERNELS for c in ("cooled", "throttled")}
    for r in valid:
        cfg = config_of(r["block"])
        if cfg:
            camp[cfg].append(r)
    e2ref = [r for r in valid if r["block"].startswith(E2_K612_PREFIX) and r.get("kernel") == KREL["rt"]]

    e4, problems = group_e4(rows, a.raw)
    limits = sorted({lim for lim, _ in e4})
    if a.limit is not None:
        lim = a.limit
    elif len(limits) == 1:
        lim = limits[0]
    elif not limits:
        print("no counted E4 runs found", file=sys.stderr)
        return 3
    else:
        print(f"E4 runs at several limits {limits}; pass --limit", file=sys.stderr)
        return 2
    cell = {k: e4.get((lim, k), []) for k in KERNELS}

    pairs = []

    def add(question: str, A: str, B: str, ra, rb, m: str, decide: bool = True) -> dict:
        sa, sb = summarise(ra, m), summarise(rb, m)
        text, overlap, diff = outcome(sa, sb, thr[m], m in PRIMARY)
        row = {"question": question, "metric": m, "A": A, "B": B,
               "A_median": sa.get("median"), "A_ci": f"{sa.get('ci_lo')}-{sa.get('ci_hi')}",
               "B_median": sb.get("median"), "B_ci": f"{sb.get('ci_lo')}-{sb.get('ci_hi')}",
               "B_minus_A": diff, "threshold": thr[m], "cis_overlap": overlap,
               "outcome": text if decide else "descriptive", "n_A": sa.get("n"), "n_B": sb.get("n")}
        pairs.append(row)
        return row

    holds = []
    for ka, kb in combinations(KERNELS, 2):
        for m in metrics:
            q = "E4" if m in PRIMARY else "E4 throughput"
            r4 = add(q, f"{ka}-{lim}", f"{kb}-{lim}", cell[ka], cell[kb], m)
            if m in PRIMARY:
                rc = add("campaign cooled", f"{ka}-cooled", f"{kb}-cooled", camp[(ka, "cooled")], camp[(kb, "cooled")], m)
                rt = add("campaign throttled 70", f"{ka}-throttled", f"{kb}-throttled",
                         camp[(ka, "throttled")], camp[(kb, "throttled")], m)
                holds.append({"ka": ka, "kb": kb, "metric": m, "e4": r4["outcome"], "cooled": rc["outcome"],
                              "t70": rt["outcome"], "diff": r4["B_minus_A"], "thr": thr[m]})
    for k in KERNELS:
        for m in PRIMARY:
            add("shift 70 -> E4 (descriptive)", f"{k}-throttled70", f"{k}-{lim}", camp[(k, "throttled")], cell[k], m,
                decide=False)
            if k == "rt":
                add("shift 70 -> E4 (descriptive)", "k612-e2-throttled70", f"rt-{lim}", e2ref, cell[k], m, decide=False)

    # --- verdict (fixed interpretation) ---
    all_e4 = [r for k in KERNELS for r in cell[k]]
    clk = values(all_e4, "arm_mhz_last120s_median")[0]
    if any(h["e4"] == "not computable" or h["cooled"] == "not computable" for h in holds):
        verdict = "Not all comparisons are computable (fewer than 3 VALID runs in a cell); no verdict."
    elif all(h["e4"] == h["cooled"] for h in holds):
        verdict = (f"All {len(holds)} kernel-pair x metric outcomes match the campaign's cooled RQ1 outcomes: the "
                   f"kernel ranking holds when the firmware throttles to about {statistics.median(clk):.0f} MHz "
                   f"(median over all E4 runs of the per-run last-120 s median) at a {lim} C limit.")
    else:
        parts = []
        for h in holds:
            if h["e4"] != h["cooled"]:
                parts.append(f"{h['ka']} vs {h['kb']}, {LABEL[h['metric']]}: E4 {lower(h['e4'], h['ka'], h['kb'])} "
                             f"({h['kb']} minus {h['ka']} = {h['diff']:.2f} us, threshold {h['thr']:.2f}), cooled "
                             f"{lower(h['cooled'], h['ka'], h['kb'])}; "
                             + ("this pair and metric had already changed at 70 C"
                                if h["cooled"] != h["t70"] else "not a 70 C edge case"))
        verdict = (f"{sum(h['e4'] == h['cooled'] for h in holds)} of {len(holds)} outcomes match the campaign's "
                   "cooled RQ1 outcomes. Different: " + "; ".join(parts) + ".")

    # --- outputs ---
    a.out.mkdir(parents=True, exist_ok=True)
    with (a.out / "e4-pairs.csv").open("w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=list(pairs[0]))
        w.writeheader()
        w.writerows(pairs)
    pts = []
    for src, k, rs in ([("campaign-70", k, camp[(k, "throttled")]) for k in KERNELS] + [("e2-k612-70", "rt", e2ref)]
                       + [(f"e4-{lim}", k, cell[k]) for k in KERNELS]):
        for r in rs:
            pts.append({"source": src, "kernel": k, "block": r["block"], "run_id": r["run_id"],
                        **{m: r.get(m, "") for m in ["arm_mhz_last120s_median", "temp_max_C"] + PRIMARY}})
    with (a.out / "e4-clock-points.csv").open("w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=["source", "kernel", "block", "run_id", "arm_mhz_last120s_median",
                                          "temp_max_C"] + PRIMARY)
        w.writeheader()
        w.writerows(pts)

    def fmt(x: object, nd: int = 2) -> str:
        return f"{x:.{nd}f}" if isinstance(x, float) else ("" if x is None else str(x))

    md = [f"# E4 summary at temp_limit={lim} C (generated by analysis/e4_compare.py; rule: paper/e4-throttling-rule.md)", "",
          "VALID runs: " + ", ".join(f"{k}-{lim} {len(cell[k])}" for k in KERNELS)
          + "; campaign " + ", ".join(f"{k}-{c} {len(camp[(k, c)])}" for k in KERNELS for c in ("cooled", "throttled"))
          + f"; E2 K612 throttled {len(e2ref)}.", ""]
    if problems:
        md += ["Not counted (name and run disagree):", ""] + [f"- {p}" for p in problems] + [""]
    md += ["## Verdict (primary metrics, fixed interpretation)", "", verdict, ""]
    if min(len(cell[k]) for k in KERNELS) < 20:
        md += ["E4 cells have fewer than 20 runs (10 per kernel by design): their intervals are wider than the "
               "campaign's 20-run intervals.", ""]
    md += ["## Kernel pairs: E4 against the campaign", "",
           "| pair | metric | E4 | campaign cooled | campaign 70 C | E4 B-A | threshold |", "|---|---|---|---|---|---|---|"]
    for h in holds:
        md.append(f"| {h['ka']} vs {h['kb']} | {LABEL[h['metric']]} | {lower(h['e4'], h['ka'], h['kb'])} | "
                  f"{lower(h['cooled'], h['ka'], h['kb'])} | {lower(h['t70'], h['ka'], h['kb'])} | "
                  f"{fmt(h['diff'])} | {fmt(h['thr'])} |")
    md += ["", "## Medians and 95 % CIs, primary metrics", "",
           "| question | A median [CI] | B median [CI] | A | B | metric | B-A | outcome |", "|---|---|---|---|---|---|---|---|"]
    for p in pairs:
        if p["metric"] in PRIMARY:
            md.append(f"| {p['question']} | {fmt(p['A_median'])} [{p['A_ci']}] | {fmt(p['B_median'])} [{p['B_ci']}] | "
                      f"{p['A']} | {p['B']} | {LABEL[p['metric']]} | {fmt(p['B_minus_A'])} | {p['outcome']} |")
    md += ["", "## Throughput within E4 (rule 2, as RQ2; higher is better)", "",
           "| A | B | metric | median A | median B | B-A | threshold | outcome |", "|---|---|---|---|---|---|---|---|"]
    for p in pairs:
        if p["question"] == "E4 throughput":
            o = {"A better": f"{p['A']} higher", "B better": f"{p['B']} higher"}.get(p["outcome"], p["outcome"])
            md.append(f"| {p['A']} | {p['B']} | {LABEL[p['metric']]} | {fmt(p['A_median'])} | {fmt(p['B_median'])} | "
                      f"{fmt(p['B_minus_A'])} | {fmt(p['threshold'])} | {o} |")
    md += ["", "## Descriptive (no decision)", "", "| kernel | measure | E4 median (min-max) | campaign 70 C median (min-max) |",
           "|---|---|---|---|"]
    for k in KERNELS:
        for m in MAXIMA + DESCRIPTIVE:
            cells = []
            for rs in (cell[k], camp[(k, "throttled")]):
                xs = values(rs, m)[0]
                cells.append(f"{statistics.median(xs):.2f} ({min(xs):.2f}-{max(xs):.2f})" if xs else "n/a")
            md.append(f"| {k} | {LABEL.get(m, LABEL_D.get(m, m))} | {cells[0]} | {cells[1]} |")
    md += ["", f"Per-run points for the metric-against-clock plot: e4-clock-points.csv ({len(pts)} rows)."]
    (a.out / "e4-summary.md").write_text("\n".join(md) + "\n", encoding="utf-8")
    print("\n".join(md))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
