#!/usr/bin/env python3
"""Synthetic test of analysis/e2_compare.py (temp dir, never data/). python3 analysis/test_e2_compare.py"""
import csv
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import e2_compare as e2  # noqa: E402

FAILS = 0
K66 = "6.6.78-rt51-e2+"


def check(name, ok):
    global FAILS
    print(("ok   " if ok else "FAIL ") + name); FAILS += not ok


def row(block, i, kernel, cond, ct, wake, la, status="VALID", iomix=600.0):
    return {"block": block, "run_id": f"r{i:02d}", "status": status, "kernel": kernel, "condition": cond,
            "ct_p99.99_us": ct, "ros_wake_us_p99.9": wake, "la_absjitter_us_p99.9": la,
            "ct_max_us": ct * 3, "ros_wake_us_max": wake * 3, "la_absjitter_us_max": la * 3,
            "bogo_s_cpu_p1": 80.0, "bogo_s_vm_p1": 20000.0, "bogo_s_iomix_p1": iomix,
            "bogo_s_cpu_p2": 80.0, "bogo_s_vm_p2": 20000.0, "bogo_s_iomix_p2": iomix,
            "arm_mhz_last120s_median": 2400.0 if cond == "cooled" else 2200.0,
            "temp_max_C": 62.0 if cond == "cooled" else 72.0, "ros_lost": 0}


def baseline():
    # Real magnitudes (corrected 2026-11-30): medians 87.0 / 73.1 / 87.0 us, so the 10 %
    # thresholds are the rule's 8.70 / 7.31 / 8.70 us. Earlier the synthetic medians were the
    # threshold values themselves, which hid a wrong input check in e2_compare.py.
    return [row("baseline-rt-cooled-1", i, "6.12.105-rt-v2+", "cooled", 87.0 + (i % 5 - 2) * 0.1,
                73.1 + (i % 5 - 2) * 0.1, 87.0 + (i % 5 - 2) * 0.1) for i in range(21)][:21]


def cells(shift_ct=0.0, n_cool=20, n_thr=10, k66_kernel=K66, extra=()):
    rows = baseline()
    for arm, kern in (("k612", "6.12.105-rt-v2+"), ("k66", k66_kernel)):
        s = shift_ct if arm == "k66" else 0.0
        for cond, n in (("cooled", n_cool), ("throttled", n_thr)):
            for i in range(n):
                rows.append(row(f"e2-{arm}-{cond}-{1 + i // 5}", i, kern, cond,
                                90.0 + s + (i % 5) * 0.2, 75.0 + (i % 5) * 0.2, 90.0 + (i % 5) * 0.2))
    rows += list(extra)
    return rows


def run(rows):
    with tempfile.TemporaryDirectory() as t:
        p = Path(t) / "runs.csv"
        cols = []
        for r in rows:
            cols += [k for k in r if k not in cols]
        with p.open("w", newline="") as f:
            w = csv.DictWriter(f, fieldnames=cols); w.writeheader(); w.writerows(rows)
        rc = e2.main(["--runs", str(p), "--out", t])
        md = (Path(t) / "e2-summary.md").read_text() if rc == 0 else ""
        pairs = list(csv.DictReader((Path(t) / "e2-pairs.csv").open())) if rc == 0 else []
    return rc, md, pairs


rc, md, pairs = run(cells())
check("identical arms -> no detectable difference verdict", rc == 0 and "No detectable difference on all three" in md)
check("counts: 20 cooled and 10 throttled per arm", "k612-cooled 20, k66-cooled 20, k612-throttled 10, k66-throttled 10" in md)
check("reduced throttled option is flagged", "fewer than 20 runs" in md)

rc, md, pairs = run(cells(shift_ct=20.0))
ct = [p for p in pairs if p["metric"] == "ct_p99.99_us"]
check("K66 +20 us on cyclictest -> K612 better in both conditions",
      len(ct) == 2 and all(p["outcome"] == "K612 better" for p in ct))
check("difference verdict names K612 lower and does not attribute to the merge", "K612 lower" in md and "not attributed to the merge alone" in md)

rc, md, pairs = run(cells(shift_ct=5.0))   # 5 us < 8.70 us threshold -> not real even if CIs separate
ct = [p for p in pairs if p["metric"] == "ct_p99.99_us"]
check("shift below 10 % threshold -> no detectable difference",
      len(ct) == 2 and all(p["outcome"] == "no detectable difference" for p in ct))
check("thresholds are the rule's 8.70 / 7.31 / 8.70 us",
      sorted({round(float(p["threshold"]), 2) for p in pairs if p["role"] == "primary"}) == [7.31, 8.7])

rows_bad = cells()
for r in rows_bad:
    if r["block"] == "baseline-rt-cooled-1":
        r["ct_p99.99_us"] = r["ct_p99.99_us"] / 10   # a baseline whose threshold is not 8.70
rc, _, _ = run(rows_bad)
check("baseline with the wrong threshold -> refuses (exit 2)", rc == 2)

bad = [row("e2-k66-cooled-9", 99, "6.12.105-rt-v2+", "cooled", 50.0, 50.0, 50.0)]
rc, md, pairs = run(cells(extra=bad))
check("block name/kernel mismatch is reported and not counted", "e2-k66-cooled-9/r99" in md and "k66-cooled 20" in md)

pil = [row("e2-pilot-1", 98, K66, "cooled", 50.0, 50.0, 50.0)]
rc, md, pairs = run(cells(extra=pil))
check("pilot block never counted", "k66-cooled 20" in md)

inv = [row("e2-k66-cooled-9", 97, K66, "cooled", 50.0, 50.0, 50.0, status="INVALID analyser capture incomplete")]
rc, md, pairs = run(cells(extra=inv))
check("INVALID run not counted", "k66-cooled 20" in md)

rows = cells(); rows = [r for r in rows if r["block"] != "baseline-rt-cooled-1"]
rc, _, _ = run(rows)
check("missing baseline -> refuses (exit 2)", rc == 2)

rc, md, _ = run(cells(n_thr=2))
check("too few throttled runs -> no verdict", "not computable" in md.lower() or "no verdict" in md)

print("FAILURES:", FAILS)
sys.exit(1 if FAILS else 0)
