#!/usr/bin/env python3
"""Synthetic test of analysis/e5a_compare.py (temp dir, never data/). python3 analysis/test_e5a_compare.py"""
import csv
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import e5a_compare as e5  # noqa: E402
import rtstats  # noqa: E402

FAILS = 0
RT = "6.12.105-rt-v2+"
BASE_CMD = "console=tty1 root=/dev/nvme0n1p2 rootwait pcie_aspm=off fixrtc"
ISO_CMD = BASE_CMD + " isolcpus=domain,managed_irq,3 irqaffinity=0-2"


def check(name, ok):
    global FAILS
    print(("ok   " if ok else "FAIL ") + name)
    FAILS += not ok


def hist_text(cpu3_tail: int) -> str:
    """4 CPUs, 100,000 samples each: 99,980 at 10 us and 20 at the tail value, so p99.99 = tail.
    CPUs 0-2 have their tail at 90 us."""
    tails = [90, 90, 90, cpu3_tail]
    lines = []
    for b in range(0, 300):
        lines.append(f"{b:06d} " + " ".join(str(99980 if b == 10 else (20 if b == t else 0)) for t in tails))
    lines.append("# Total: 100000 100000 100000 100000")
    lines.append("# Max Latencies: " + " ".join(str(t) for t in tails))
    lines.append("# Histogram Overflows: 0 0 0 0")
    return "\n".join(lines) + "\n"


def row(block, rid, ct3, wake, la, status="VALID", kernel=RT, cond="cooled", iomix=600.0):
    return {"block": block, "run_id": rid, "status": status, "kernel": kernel, "condition": cond,
            "ct_p99.99_us": 87.0, "ros_wake_us_p99.9": wake, "la_absjitter_us_p99.9": la,
            "ct_max_us": 120, "ct_max_per_cpu_us": f"90 90 90 {ct3}", "ros_wake_us_max": wake * 2,
            "la_absjitter_us_max": la * 2, "temp_max_C": 62.0, "ros_lost": 0,
            **{f"bogo_s_{s}_{p}": v for p in ("p1", "p2") for s, v in (("cpu", 80.0), ("vm", 20000.0), ("iomix", iomix))},
            "_ct3": ct3}


def baseline():
    return [{**row("baseline-rt-cooled-1", f"b{i:02d}", 90, 73.1 + (i % 5 - 2) * 0.1, 87.0 + (i % 5 - 2) * 0.1),
             "ct_p99.99_us": 87.0 + (i % 5 - 2) * 0.1} for i in range(20)]


def cells(b_ct3=90, b_wake=72.0, b_la=86.0, n=10, extra=()):
    rows = baseline()
    for arm, (ct3, wake, la) in (("a", (90, 72.0, 86.0)), ("b", (b_ct3, b_wake, b_la))):
        for i in range(n):
            rows.append(row(f"e5a-{arm}-{1 + i // 5}", f"{arm}{i:02d}", ct3 + (i % 5), wake + (i % 5) * 0.2, la + (i % 5) * 0.2))
    rows += list(extra)
    return rows


def run(rows, cmd_override=None):
    with tempfile.TemporaryDirectory() as t:
        t = Path(t)
        for r in rows:
            d = t / "raw" / r["block"] / r["run_id"]
            d.mkdir(parents=True)
            d.joinpath("cyclictest-hist.txt").write_text(hist_text(r["_ct3"]))
            arm = e5.arm_of(r["block"])
            cmd = ISO_CMD if arm == "B" else BASE_CMD
            cpu = "3" if arm == "B" else ""
            cmd, cpu = (cmd_override or {}).get(r["run_id"], (cmd, cpu))
            d.joinpath("manifest.env").write_text(f"cmdline={cmd}\n")
            d.joinpath("params.env").write_text(f'LOOP_CPU="{cpu}"\n')
        p = t / "runs.csv"
        cols = []
        for r in rows:
            cols += [k for k in r if k not in cols and k != "_ct3"]
        with p.open("w", newline="") as f:
            w = csv.DictWriter(f, fieldnames=cols, extrasaction="ignore")
            w.writeheader()
            w.writerows(rows)
        rc = e5.main(["--runs", str(p), "--raw", str(t / "raw"), "--out", str(t)])
        md = (t / "e5a-summary.md").read_text(encoding="utf-8") if rc == 0 else ""
        pairs = list(csv.DictReader((t / "e5a-pairs.csv").open())) if rc == 0 else []
    return rc, md, pairs


check("cpu percentile helper: tail value read from CPU 3's column",
      rtstats.cyclictest_cpu_percentile(rtstats.CyclictestHist(list(range(300)),
                                                               [[0] * 300] * 3 + [[99980 if b == 10 else (20 if b == 55 else 0) for b in range(300)]],
                                                               [0, 0, 0, 55], [0, 0, 0, 0]), 3, 0.9999) == 55)

rc, md, pairs = run(cells())
check("arms alike -> no detectable difference verdict", rc == 0 and "No detectable difference on all three" in md)
check("counts: 10 per arm", "reference (A) 10, tuned (B) 10" in md)
check("10-run note present", "fewer than 20 runs" in md)
check("CPU 3 metric is computed from the histogram",
      any(p["metric"] == e5.CT3 and abs(float(p["A_median"]) - 92.0) < 1e-9 for p in pairs))

rc, md, pairs = run(cells(b_ct3=40, b_wake=60.0, b_la=70.0))
check("tuned lower on all three -> tuned-lower verdict", "Tuned (B) lower on all three" in md)

rc, md, pairs = run(cells(b_ct3=40, b_wake=72.0, b_la=86.0))
check("tuned lower only at the kernel layer -> mixed, per metric", "Mixed outcome" in md and "tuned (B) lower" in md)

rc, md, pairs = run(cells(b_ct3=85))   # 5 us < 8.70 threshold
check("CPU 3 shift below the threshold -> no detectable difference",
      any(p["metric"] == e5.CT3 and p["outcome"] == "no detectable difference" for p in pairs))

bad = cells()
over = {"b00": (BASE_CMD, "3")}                     # a tuned run that booted without isolation
rc, md, _ = run(bad, cmd_override=over)
check("tuned run without isolation tokens: reported, not counted", "e5a-b-1/b00" in md and "tuned (B) 9" in md)
over = {"a00": (ISO_CMD, "")}                       # a reference run with isolation on
rc, md, _ = run(cells(), cmd_override=over)
check("reference run with isolation: reported, not counted", "e5a-a-1/a00" in md and "reference (A) 9" in md)
over = {"b01": (ISO_CMD, "")}                       # tuned cmdline but loop not pinned
rc, md, _ = run(cells(), cmd_override=over)
check("tuned run with LOOP_CPU empty: not counted", "e5a-b-1/b01" in md)

pil = [row("pilot-e5a-b-1", "p1", 10, 50.0, 50.0)]
rc, md, _ = run(cells(extra=pil))
check("pilot block never counted", "tuned (B) 10" in md and "pilot-e5a" not in md)
inv = [row("e5a-a-3", "inv", 10, 50.0, 50.0, status="INVALID analyser capture incomplete")]
rc, md, _ = run(cells(extra=inv))
check("INVALID run not counted", "reference (A) 10" in md)

rows = [r for r in cells() if r["block"] != "baseline-rt-cooled-1"]
rc, _, _ = run(rows)
check("missing baseline -> refuses (exit 2)", rc == 2)
rc, md, _ = run(cells(n=2))
check("too few runs -> no verdict", "no verdict" in md)

print("FAILURES:", FAILS)
sys.exit(1 if FAILS else 0)
