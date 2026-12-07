#!/usr/bin/env python3
"""Tests for analysis/x86_compare.py: metric extraction on the REAL dry-run directory (read-only),
round/decision logic on synthetic records, and the Pi outcome table. python analysis/test_x86_compare.py"""
import random
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import x86_compare as xc  # noqa: E402

FAILS = 0


def check(name, ok):
    global FAILS
    print(("ok   " if ok else "FAIL ") + name); FAILS += not ok


# 1. Metric extraction on the real dry run (RT kernel, 60 s phases, turbo on), never modified.
DRY = xc.REPO / "data/raw/x86-setup-2026-11-22/dryrun-now-x86-20261121T201318/dryrun-now-x86-20261121T201318"
r = xc.run_metrics(DRY)
check("dry run: VALID", r["status"] == "VALID")
check("dry run: cyclictest p99.99 = 10 us", r.get("ct_p99.99_us") == 10)
check("dry run: ROS 2 wake p99.9 = 11.136 us", abs(float(r.get("ros_wake_us_p99.9", 0)) - 11.136) < 1e-6)
check("dry run: 0 messages lost", r.get("ros_lost") == 0)
check("dry run: stress cpu phase 1 = 19939.25", r.get("bogo_s_cpu_1") == 19939.25)
check("dry run: RAPL package power phase 1 ~72 W", 70 < float(r.get("rapl_pkg_w_p1") or 0) < 75)
check("dry run: RAPL package power phase 2 ~72 W", 70 < float(r.get("rapl_pkg_w_p2") or 0) < 75)
check("dry run: name does not match the sequencer pattern -> no round", r["round"] == -1)

# 2. Pi cooled outcomes from the real compare-summary.md.
pi = xc.pi_cooled_outcomes()
check("Pi: voluntary vs preempt cyclictest -> none", pi.get(("voluntary", "preempt", "cyclictest p99.99 (us)")) == "none")
check("Pi: voluntary vs rt cyclictest -> rt", pi.get(("voluntary", "rt", "cyclictest p99.99 (us)")) == "rt")
check("Pi: preempt vs rt ROS 2 wake -> none", pi.get(("preempt", "rt", "ROS 2 wake p99.9 (us)")) == "none")
check("Pi: voluntary vs preempt ROS 2 wake -> preempt", pi.get(("voluntary", "preempt", "ROS 2 wake p99.9 (us)")) == "preempt")
check("Pi: only cooled rows (27 = 3 pairs x 9 metrics: 3 latency + 6 throughput)", len(pi) == 27)
check("Pi: phase-2 iomix voluntary vs rt -> voluntary (RT's iomix drop)", pi.get(("voluntary", "rt", "iomix bogo-ops/s phase 2")) == "voluntary")

# 3. Decision logic end to end on synthetic records (run_metrics replaced; directories are empty).
rng = random.Random(1)
table = {}
with tempfile.TemporaryDirectory() as td:
    runs = Path(td) / "runs"; runs.mkdir()
    for rnd in range(1, 11):
        for p_off, k in enumerate(("voluntary", "preempt", "rt")):
            name = f"x86-{k}-r{rnd:02d}-p{3 * (rnd - 1) + p_off}-20261127T0000{rnd:02d}Z"
            (runs / name).mkdir()
            ct = {"voluntary": 41, "preempt": 40, "rt": 10}[k] + rng.uniform(-1, 1)   # rt clearly better
            wake = 12 + rng.uniform(-0.5, 0.5)                                       # all alike
            status = "VALID"
            if rnd == 5 and k == "rt":
                status = "INVALID start temperature not reached in 1800s"            # round 5 not counted
            table[name] = {"run_id": name, "model": k, "round": rnd, "position": 3 * (rnd - 1) + p_off,
                           "status": status, "ct_p99.99_us": ct, "ros_wake_us_p99.9": wake,
                           "harness_sha256": "abc12345", "no_turbo_during_run": "1",
                           "bogo_s_cpu_1": 9000.0, "bogo_s_vm_1": 60000.0, "bogo_s_iomix_1": 400.0,
                           "bogo_s_cpu_2": 9000.0, "bogo_s_vm_2": 60000.0, "bogo_s_iomix_2": 400.0,
                           "rapl_pkg_w_p1": 34.0 + (1.5 if k == "voluntary" else 0), "rapl_pkg_w_p2": 34.0}
    # an extra INVALID attempt in round 3 (repeated in place) must not stop round 3 from counting
    bad = "x86-preempt-r03-p7-20261127T000301Z"; (runs / bad).mkdir()
    table[bad] = {"run_id": bad, "model": "preempt", "round": 3, "position": 7, "status": "INVALID a login session started"}
    orig = xc.run_metrics
    xc.run_metrics = lambda d: dict(table[d.name])
    xc.REPO = Path(td); (Path(td) / "data/derived").mkdir(parents=True)
    xc.PI_SUMMARY = Path(__file__).resolve().parent.parent / "data/derived/compare-summary.md"
    xc.main(["x", str(runs), "x86-test"])
    md = (Path(td) / "data/derived/x86-test-compare.md").read_text()
    xc.run_metrics = orig
check("rounds: 9 counted (round 5 lacks a VALID rt run)", "Counted rounds: 9" in md and "round 5: not counted" in md)
check("rounds: INVALID repeat in round 3 reported, round 3 counted", "x86-preempt-r03-p7" in md and "round 3: not counted" not in md)
check("primary: voluntary - rt -> rt better", "| voluntary - rt | 9 |" in md and "rt better" in md)
check("primary: voluntary - preempt cyclictest -> no detectable difference",
      md.split("### cyclictest")[1].split("###")[0].count("no detectable difference") == 1)
wake = md.split("### ROS 2 wake")[1].split("###")[0]
check("primary: ROS 2 wake all alike -> 3x no detectable difference", wake.count("no detectable difference") == 3)
power = md.split("### RAPL package power, phase 1")[1].split("###")[0]
check("secondary: +1.5 W (4.4 %) on voluntary -> real difference", "real difference (voluntary higher)" in power)
gen = md.split("## Generality check")[1]
check("generality: voluntary vs rt cyclictest same as Pi", "| voluntary vs rt | cyclictest p99.99 (us) | rt | rt | yes |" in gen)
check("generality: preempt vs rt ROS 2 wake same as Pi (none)", "| preempt vs rt | ROS 2 wake p99.9 (us) | none | none | yes |" in gen)
check("generality: voluntary vs preempt ROS 2 wake differs from Pi", "| voluntary vs preempt | ROS 2 wake p99.9 (us) | none | preempt | no |" in gen)
print("FAILURES:", FAILS)
sys.exit(1 if FAILS else 0)
