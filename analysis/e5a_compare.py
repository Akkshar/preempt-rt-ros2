#!/usr/bin/env python3
"""E5a rule (paper/e5a-isolation-rule.md, AGREED 2026-12-02): the RT kernel out of the box (arm A)
against a tuned setup with CPU 3 isolated and the loop pinned to it (arm B). Cooled. Stdlib only.

    python3 analysis/derive.py --out data/derived/runs-e5a.csv baseline-rt-cooled-1 \n        campaign-rt-cooled-a campaign-rt-cooled-b e2-k612-cooled-1 e2-k612-cooled-2 e2-k612-cooled-3 \n        e2-k612-cooled-4 e5a-a-1 e5a-b-1 e5a-b-2 e5a-a-2
    python3 analysis/e5a_compare.py [--runs data/derived/runs-e5a.csv]

Runs: VALID rows of blocks e5a-<a|b>-<n> (pilot-e5a-* never counted). A run counts only if its raw
files agree with its arm: kernel 6.12.105-rt-v2+, condition cooled; arm A with no isolcpus= or
irqaffinity= on its recorded command line and LOOP_CPU empty in its params.env; arm B with both
isolation tokens and LOOP_CPU=3. Disagreements are reported and the run is not counted.

Primary metrics: cyclictest p99.99 on CPU 3 (from the run's histogram column; the isolated CPU in B,
the same CPU in A), ROS 2 wake p99.9, analyser jitter p99.9. Decision (analysis-rule.md rule 2):
differ only if the seeded bootstrap 95 % CIs of the medians do not overlap and the medians differ by
at least 10 % of the RT-cooled baseline median (8.70 / 7.31 / 8.70 us). Throughput gets rule 2 as in
RQ2. Pooled cyclictest, maxima, per-CPU maxima, message loss, temperature and the campaign RT-cooled
and E2 K612-cooled medians are descriptive.

Writes data/derived/e5a-pairs.csv and e5a-summary.md.
"""
from __future__ import annotations

import argparse
import csv
import statistics
import sys
from pathlib import Path

import rtstats
from compare import LABEL, MAXIMA, SMALLEST_FRACTION, THROUGHPUT, outcome, summarise, values

REPO = Path(__file__).resolve().parent.parent
RAW = REPO / "data" / "raw"
DERIVED = REPO / "data" / "derived"
BASE_BLOCK = "baseline-rt-cooled-1"
EXPECTED_THRESHOLD = {"ct_p99.99_us": 8.70, "ros_wake_us_p99.9": 7.31, "la_absjitter_us_p99.9": 8.70}
RT = "6.12.105-rt-v2+"
TOKENS = ("isolcpus=domain,managed_irq,3", "irqaffinity=0-2")
CPU = 3
CT3 = "ct_cpu3_p99.99_us"
PRIMARY = [CT3, "ros_wake_us_p99.9", "la_absjitter_us_p99.9"]
THRESHOLD_OF = {CT3: "ct_p99.99_us", "ros_wake_us_p99.9": "ros_wake_us_p99.9",
                "la_absjitter_us_p99.9": "la_absjitter_us_p99.9"}
LABEL_E5A = {CT3: "cyclictest p99.99 on CPU 3 (us)", "temp_max_C": "max temperature (C)",
             "ros_lost": "ROS 2 messages lost", **LABEL}
DESCRIPTIVE = ["ct_p99.99_us", "temp_max_C", "ros_lost"]
REFERENCE = {"campaign RT cooled": ("campaign-rt-cooled-a", "campaign-rt-cooled-b"),
             "E2 K612 cooled": ("e2-k612-cooled-1", "e2-k612-cooled-2", "e2-k612-cooled-3", "e2-k612-cooled-4")}


def arm_of(block: str) -> str | None:
    p = block.split("-")
    if len(p) == 3 and p[0] == "e5a" and p[1] in ("a", "b") and p[2].isdigit():
        return p[1].upper()
    return None


def env_file(path: Path) -> dict[str, str]:
    return rtstats.read_env(path) if path.exists() else {}


def isolation_of(cmdline: str) -> bool | None:
    words = cmdline.split()
    have = [t in words for t in TOKENS]
    if all(have):
        return True
    if not any(have) and not any(w.startswith(("isolcpus=", "irqaffinity=")) for w in words):
        return False
    return None


def cpu3_p9999(raw: Path, r: dict[str, str]) -> object:
    h = raw / r["block"] / r["run_id"] / "cyclictest-hist.txt"
    if not h.exists():
        return ""
    hist = rtstats.parse_cyclictest_hist(h)
    return rtstats.cyclictest_cpu_percentile(hist, CPU, 0.9999) if hist.threads > CPU else ""


def group(rows: list[dict[str, str]], raw: Path):
    arms: dict[str, list[dict]] = {"A": [], "B": []}
    problems: list[str] = []
    for r in rows:
        arm = arm_of(r["block"])
        if arm is None or r["status"] != "VALID":
            continue
        d = raw / r["block"] / r["run_id"]
        iso = isolation_of(env_file(d / "manifest.env").get("cmdline", ""))
        cpu = rtstats.read_params(d / "params.env").get("LOOP_CPU", "").strip('"') if (d / "params.env").exists() else None
        why = []
        if r.get("kernel") != RT:
            why.append(f"kernel {r.get('kernel')}")
        if r.get("condition") != "cooled":
            why.append(f"condition {r.get('condition')}")
        if arm == "B" and (iso is not True or cpu != "3"):
            why.append(f"isolation {iso}, LOOP_CPU {cpu!r}")
        if arm == "A" and (iso is not False or cpu != ""):
            why.append(f"isolation {iso}, LOOP_CPU {cpu!r}")
        if why:
            problems.append(f"{r['block']}/{r['run_id']}: arm {arm} but run says {', '.join(why)}; not counted")
            continue
        arms[arm].append({**r, CT3: cpu3_p9999(raw, r)})
    return arms, problems


def interpret(prim: dict[str, str]) -> str:
    if any(o == "not computable" for o in prim.values()):
        return "Not all comparisons are computable (fewer than 3 VALID runs in an arm); no verdict."
    if all(o == "B better" for o in prim.values()):
        return ("Tuned (B) lower on all three primary metrics: on this board, giving the loop an isolated CPU "
                "shortens its tails at every layer, by the amounts in the table. Out of the box is measurably short "
                "of the tuned case.")
    if all(o == "no detectable difference" for o in prim.values()):
        return ("No detectable difference on all three primary metrics: on this board, the out-of-the-box RT kernel's "
                "tails are within the study's smallest difference of interest of this tuned setup.")
    parts = [f"{LABEL_E5A[m]}: " + {"A better": "reference (A) lower", "B better": "tuned (B) lower"}.get(o, o)
             for m, o in prim.items()]
    return "Mixed outcome, reported per metric without a general statement: " + "; ".join(parts) + "."


def main(argv: list[str]) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--runs", type=Path, default=DERIVED / "runs-e5a.csv")
    ap.add_argument("--raw", type=Path, default=RAW)
    ap.add_argument("--out", type=Path, default=DERIVED)
    a = ap.parse_args(argv)
    rows = list(csv.DictReader(a.runs.open()))
    valid = [r for r in rows if r["status"] == "VALID"]
    base = [r for r in valid if r["block"] == BASE_BLOCK]
    base_med = {m: statistics.median(values(base, m)[0])
                for m in list(EXPECTED_THRESHOLD) + THROUGHPUT if values(base, m)[0]}
    for m, want in EXPECTED_THRESHOLD.items():
        if m not in base_med or round(SMALLEST_FRACTION * base_med[m], 2) != want:
            print(f"baseline check failed for {m}: median {base_med.get(m)} (threshold expected {want})", file=sys.stderr)
            return 2
    thr = {m: SMALLEST_FRACTION * base_med[THRESHOLD_OF.get(m, m)] for m in PRIMARY + THROUGHPUT}

    arms, problems = group(rows, a.raw)
    pairs, prim = [], {}
    for m in PRIMARY + THROUGHPUT:
        sa, sb = summarise(arms["A"], m), summarise(arms["B"], m)
        text, overlap, diff = outcome(sa, sb, thr[m], m in PRIMARY)
        if m in PRIMARY:
            prim[m] = text
        pairs.append({"metric": m, "role": "primary" if m in PRIMARY else "throughput",
                      "A_median": sa.get("median"), "A_ci": f"{sa.get('ci_lo')}-{sa.get('ci_hi')}",
                      "B_median": sb.get("median"), "B_ci": f"{sb.get('ci_lo')}-{sb.get('ci_hi')}",
                      "B_minus_A": diff, "threshold": thr[m], "cis_overlap": overlap,
                      "outcome": text.replace("A better", "reference (A) better").replace("B better", "tuned (B) better"),
                      "n_A": sa.get("n"), "n_B": sb.get("n")})
    a.out.mkdir(parents=True, exist_ok=True)
    with (a.out / "e5a-pairs.csv").open("w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=list(pairs[0]))
        w.writeheader()
        w.writerows(pairs)

    def fmt(x: object) -> str:
        return f"{x:.2f}" if isinstance(x, float) else ("" if x is None else str(x))

    md = ["# E5a summary (generated by analysis/e5a_compare.py; rule: paper/e5a-isolation-rule.md)", "",
          f"VALID runs: reference (A) {len(arms['A'])}, tuned (B) {len(arms['B'])}.", ""]
    if problems:
        md += ["Not counted (arm and run disagree):", ""] + [f"- {p}" for p in problems] + [""]
    md += ["## Verdict (primary metrics, fixed interpretation)", "", interpret(prim), ""]
    if min(len(arms["A"]), len(arms["B"])) < 20:
        md += ["Each arm has fewer than 20 runs (10 by design): the intervals are wider than the campaign's.", ""]
    md += ["| metric | reference A median [95 % CI] | tuned B median [95 % CI] | B - A | threshold | outcome |",
           "|---|---|---|---|---|---|"]
    for p in pairs:
        md.append(f"| {LABEL_E5A.get(p['metric'], p['metric'])} | {fmt(p['A_median'])} [{p['A_ci']}] | "
                  f"{fmt(p['B_median'])} [{p['B_ci']}] | {fmt(p['B_minus_A'])} | {fmt(p['threshold'])} | {p['outcome']} |")
    md += ["", "## Descriptive (no decision)", "", "| measure | reference A median (min-max) | tuned B median (min-max) |",
           "|---|---|---|"]
    for m in DESCRIPTIVE + MAXIMA:
        cells = []
        for arm in ("A", "B"):
            xs = values(arms[arm], m)[0]
            cells.append(f"{statistics.median(xs):.2f} ({min(xs):.2f}-{max(xs):.2f})" if xs else "n/a")
        md.append(f"| {LABEL_E5A.get(m, m)} | {cells[0]} | {cells[1]} |")
    for arm in ("A", "B"):
        per_cpu = [r.get("ct_max_per_cpu_us", "") for r in arms[arm] if r.get("ct_max_per_cpu_us")]
        if per_cpu:
            cols = list(zip(*[[int(v) for v in s.split()] for s in per_cpu]))
            md.append(f"| cyclictest max per CPU, arm {arm} (median over runs) | "
                      + ", ".join(f"CPU {i}: {statistics.median(c):.0f}" for i, c in enumerate(cols)) + " | |")
    md += ["", "## Other RT-kernel cooled runs (descriptive, other sessions)", "",
           "| group | n | " + " | ".join(LABEL_E5A[m] for m in PRIMARY) + " |", "|---|---|" + "---|" * len(PRIMARY)]
    for name, blocks in REFERENCE.items():
        rs = [dict(r) for r in valid if r["block"] in blocks]
        for r in rs:
            r[CT3] = cpu3_p9999(a.raw, r)
        meds = []
        for m in PRIMARY:
            xs = values(rs, m)[0]
            meds.append(f"{statistics.median(xs):.2f}" if xs else "n/a")
        md.append(f"| {name} | {len(rs)} | " + " | ".join(meds) + " |")
    (a.out / "e5a-summary.md").write_text("\n".join(md) + "\n", encoding="utf-8")
    print("\n".join(md))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
