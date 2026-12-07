#!/usr/bin/env python3
"""Synthetic test of analysis/e4_compare.py (temp dir, never data/). python3 analysis/test_e4_compare.py"""
import csv
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import e4_compare as e4  # noqa: E402

FAILS = 0
KREL = {k: f"6.12.105-{k}-v2+" for k in ("voluntary", "preempt", "rt")}


def check(name, ok):
    global FAILS
    print(("ok   " if ok else "FAIL ") + name)
    FAILS += not ok


def row(block, rid, kernel, cond, ct, wake, la, status="VALID", clock=2200.0):
    return {"block": block, "run_id": rid, "status": status, "kernel": kernel, "condition": cond,
            "ct_p99.99_us": ct, "ros_wake_us_p99.9": wake, "la_absjitter_us_p99.9": la,
            "ct_max_us": ct * 3, "ros_wake_us_max": wake * 3, "la_absjitter_us_max": la * 3,
            **{f"bogo_s_{s}_{p}": v for p in ("p1", "p2") for s, v in (("cpu", 80.0), ("vm", 20000.0), ("iomix", 600.0))},
            "arm_mhz_last120s_median": clock, "arm_mhz_meas_min": clock - 300, "temp_max_C": 70.0,
            "time_to_first_throttle_s": 1.0, "ros_lost": 0}


def baseline():
    # Real magnitudes: medians 87.0 / 73.1 / 87.0 us, so the thresholds are 8.70 / 7.31 / 8.70 us.
    return [row("baseline-rt-cooled-1", f"b{i:02d}", KREL["rt"], "cooled", 87.0 + (i % 5 - 2) * 0.1,
                73.1 + (i % 5 - 2) * 0.1, 87.0 + (i % 5 - 2) * 0.1, clock=2400.0) for i in range(20)]


def cells(cool_rt=0.0, t70_rt=0.0, e4_rt=0.0, n_e4=10, lim=60, extra=(), fw=None):
    """Values 90 us + noise; the *_rt shifts move RT's cyclictest p99.99 (negative = RT lower)."""
    rows, manif = baseline(), {}
    for k in KREL:
        for cond, shift, n in (("cooled", cool_rt, 20), ("throttled", t70_rt, 20)):
            for i in range(n):
                s = shift if k == "rt" else 0.0
                rows.append(row(f"campaign-{k}-{cond}-{'ab'[i // 10]}", f"c-{k}-{cond}-{i:02d}", KREL[k], cond,
                                90.0 + s + (i % 5) * 0.2, 75.0 + (i % 5) * 0.2, 90.0 + (i % 5) * 0.2,
                                clock=2400.0 if cond == "cooled" else 2200.0))
        for i in range(n_e4):
            s = e4_rt if k == "rt" else 0.0
            b = f"e4-{lim}-{k}-{1 + i // 5}"
            r = row(b, f"e-{k}-{i:02d}", KREL[k], "throttled", 90.0 + s + (i % 5) * 0.2, 75.0 + (i % 5) * 0.2,
                    90.0 + (i % 5) * 0.2, clock=1800.0)
            rows.append(r)
            manif[(b, r["run_id"])] = str(lim if fw is None else fw)
    for i in range(10):
        rows.append(row(f"e2-k612-throttled-{1 + i // 5}", f"x{i:02d}", KREL["rt"], "throttled", 90.0, 75.0, 90.0))
    for r, lim_txt in extra:
        rows.append(r)
        if lim_txt is not None:
            manif[(r["block"], r["run_id"])] = lim_txt
    return rows, manif


def run(rows_manif, *args):
    rows, manif = rows_manif
    with tempfile.TemporaryDirectory() as t:
        t = Path(t)
        p = t / "runs.csv"
        cols = []
        for r in rows:
            cols += [k for k in r if k not in cols]
        with p.open("w", newline="") as f:
            w = csv.DictWriter(f, fieldnames=cols)
            w.writeheader()
            w.writerows(rows)
        for (b, rid), lim in manif.items():
            d = t / "raw" / b / rid
            d.mkdir(parents=True)
            (d / "manifest.env").write_text(f"condition=throttled\nfw_temp_limit={lim}\n")
        rc = e4.main(["--runs", str(p), "--raw", str(t / "raw"), "--out", str(t), *args])
        md = (t / "e4-summary.md").read_text(encoding="utf-8") if rc == 0 else ""
        pairs = list(csv.DictReader((t / "e4-pairs.csv").open())) if rc == 0 else []
        pts = list(csv.DictReader((t / "e4-clock-points.csv").open())) if rc == 0 else []
    return rc, md, pairs, pts


rc, md, pairs, pts = run(cells())
check("all kernels alike everywhere -> ranking holds", rc == 0 and "All 9 kernel-pair x metric outcomes match" in md)
check("verdict names the clock and the limit", "about 1800 MHz" in md and "at a 60 C limit" in md)
check("counts: 10 per kernel at 60", "voluntary-60 10, preempt-60 10, rt-60 10" in md)
check("10-run note present", "fewer than 20 runs" in md)
check("points file: campaign 70, E2 and E4 rows",
      {p["source"] for p in pts} == {"campaign-70", "e2-k612-70", "e4-60"} and len(pts) == 60 + 10 + 30)
check("shift table has the E2 K612 reference for RT", any(p["A"] == "k612-e2-throttled70" for p in pairs))
check("shift rows are descriptive only",
      all(p["outcome"] == "descriptive" for p in pairs if p["question"].startswith("shift")))

rc, md, pairs, _ = run(cells(cool_rt=-20.0, t70_rt=-20.0, e4_rt=-20.0))
check("RT 20 us lower everywhere -> ranking holds", "All 9 kernel-pair x metric outcomes match" in md)
e4ct = [p for p in pairs if p["question"] == "E4" and p["metric"] == "ct_p99.99_us" and p["B"] == "rt-60"]
check("E4 cyclictest: RT better in both RT pairs", len(e4ct) == 2 and all(p["outcome"] == "B better" for p in e4ct))
check("thresholds are the rule's 8.70 / 7.31 / 8.70 us",
      sorted({round(float(p["threshold"]), 2) for p in pairs if p["question"] == "E4"}) == [7.31, 8.7])

rc, md, _, _ = run(cells(cool_rt=-20.0, t70_rt=-20.0, e4_rt=0.0))
check("RT lead lost at E4 -> 7 of 9 match, not a 70 C edge case",
      "7 of 9 outcomes match" in md and "not a 70 C edge case" in md and "this pair and metric had already" not in md)
check("difference names the cooled outcome", "cooled rt lower" in md)

rc, md, _, _ = run(cells(cool_rt=-20.0, t70_rt=0.0, e4_rt=0.0))
check("RT lead already lost at 70 C -> flagged as an earlier change", "had already changed at 70 C" in md)

rc, md, _, _ = run(cells(cool_rt=-5.0, t70_rt=-5.0, e4_rt=0.0))   # 5 < 8.70 threshold everywhere
check("shift below the threshold -> no detectable difference -> holds", "All 9 kernel-pair x metric outcomes match" in md)

bad = (row("e4-60-rt-3", "bad1", KREL["voluntary"], "throttled", 50.0, 50.0, 50.0), "60")
rc, md, _, _ = run(cells(extra=[bad]))
check("kernel mismatch reported and not counted", "e4-60-rt-3/bad1" in md and "rt-60 10" in md)

badlim = (row("e4-60-rt-3", "bad2", KREL["rt"], "throttled", 50.0, 50.0, 50.0), "70")
rc, md, _, _ = run(cells(extra=[badlim]))
check("firmware limit mismatch reported and not counted", "e4-60-rt-3/bad2" in md and "firmware limit 70" in md and "rt-60 10" in md)

nomanif = (row("e4-60-rt-3", "bad3", KREL["rt"], "throttled", 50.0, 50.0, 50.0), None)
rc, md, _, _ = run(cells(extra=[nomanif]))
check("missing manifest -> not counted", "e4-60-rt-3/bad3" in md and "rt-60 10" in md)

pil = (row("pilot-e4-60-rt-1", "p1", KREL["rt"], "throttled", 50.0, 50.0, 50.0), "60")
rc, md, _, _ = run(cells(extra=[pil]))
check("pilot block never counted", "rt-60 10" in md and "pilot-e4" not in md)

inv = (row("e4-60-rt-3", "inv1", KREL["rt"], "throttled", 50.0, 50.0, 50.0,
           status="INVALID analyser capture incomplete"), "60")
rc, md, _, _ = run(cells(extra=[inv]))
check("INVALID run not counted", "rt-60 10" in md)

rows, manif = cells()
rc, _, _, _ = run(([r for r in rows if r["block"] != "baseline-rt-cooled-1"], manif))
check("missing baseline -> refuses (exit 2)", rc == 2)

rc, md, _, _ = run(cells(n_e4=2))
check("too few E4 runs -> no verdict", "no verdict" in md)

r60, m60 = cells(lim=60)
r65, m65 = cells(lim=65)
both = (r60 + [r for r in r65 if r["block"].startswith("e4-65")], {**m60, **m65})
rc, _, _, _ = run(both)
check("runs at two limits without --limit -> refuses (exit 2)", rc == 2)
rc, md, _, _ = run(both, "--limit", "65")
check("--limit 65 picks the 65 runs", rc == 0 and "temp_limit=65" in md and "rt-65 10" in md)

rows, manif = cells()
rc, _, _, _ = run(([r for r in rows if not r["block"].startswith("e4-")], {}))
check("no E4 runs -> exit 3", rc == 3)

print("FAILURES:", FAILS)
sys.exit(1 if FAILS else 0)
