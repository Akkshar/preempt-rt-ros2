#!/usr/bin/env python3
"""Synthetic test of analysis/iomix_check.py (temp dir, never data/raw). python3 analysis/test_iomix_check.py"""
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import iomix_check as ic  # noqa: E402

FAILS = 0


def check(name, ok):
    global FAILS
    print(("ok   " if ok else "FAIL ") + name); FAILS += not ok


def make(root: Path, i: int, v: str, iomix_ops: int, softnet: int):
    d = root / f"{i:02d}-{v}"; d.mkdir()
    (d / "run.env").write_text(f"variant={v}\nstart_temp_mC=45000\n")
    # 600 s real; iomix usr 25 + sys 75 = 100 CPU s -> ops per CPU s = iomix_ops / 100
    (d / "stress.txt").write_text(
        "stress-ng: metrc: [1] cpu    50000  600.00  1200.00  12.00  83.33  41.25\n"
        "stress-ng: metrc: [1] vm  13000000  600.00   260.00  35.00  21666.67  44067.80\n"
        f"stress-ng: metrc: [1] iomix  {iomix_ops}  600.00  25.00  75.00  {iomix_ops / 600:.2f}  {iomix_ops / 100:.2f}\n")
    for t, n in (("before", 0), ("after", softnet)):
        (d / f"softirqs-{t}.txt").write_text(f"   CPU0 CPU1\n NET_RX: {n} 0\n BLOCK: {n // 2} 0\n")
        (d / f"threads-{t}.txt").write_text(f"  10 FF 50 0 00:00:{5 if t == 'before' else 9:02d} irq/40-nvme0q1\n"
                                            f"  11 TS - 1 00:00:01 ksoftirqd/1\n")
    (d / "monitor.csv").write_text("t_wall_ns,temp_mC,throttled,arm_khz,fan_state\n1,50000,0x0,2400000,4\n2,61000,0x0,2400000,4\n")
    (d / "throttled-after.txt").write_text("0x0\n")


def run(case: dict, extra: tuple = ()) -> str:
    with tempfile.TemporaryDirectory() as td:
        root = Path(td) / "iomix-check-test"; root.mkdir()
        der = Path(td) / "derived"; der.mkdir()
        ic.REPO = Path(td); (Path(td) / "data").mkdir(); (Path(td) / "data/derived").mkdir()
        i = 0
        for v, vals in case.items():
            for x in vals:
                i += 1; make(root, i, v, x, 1000 * x // 100)
        sys.argv = ["x", str(root), *extra]
        ic.main()
        return (Path(td) / "data/derived/iomix-check-test.md").read_text()


# ops per CPU s = ops / 100. A ~2,900 (reproduces), C ~4,900, B ~4,800 -> both differ from A.
md = run({"A": [290000, 292000, 288000], "B": [480000, 478000, 482000], "C": [490000, 488000, 492000]})
check("A reproduces", "within the campaign range" in md)
check("A vs C differ", "A vs C: differ" in md)
check("A vs B differ", "A vs B: differ" in md)
check("softirq table present", "softirq_NET_RX" in md and "kcpu_s_irq threads" in md)
# B like A -> no detectable difference; C differs.
md = run({"A": [290000, 292000, 288000], "B": [291000, 289000, 295000], "C": [490000, 488000, 492000]})
check("B like A -> no detectable difference", "A vs B: no detectable difference" in md)
# A outside campaign range -> not interpretable.
md = run({"A": [450000, 452000, 448000], "B": [480000, 478000, 482000], "C": [490000, 488000, 492000]})
check("A not reproducing -> nothing concluded", "OUTSIDE" in md and "A vs C" not in md)
# Overlapping ranges -> no difference even if medians differ a lot.
md = run({"A": [290000, 292000, 600000], "B": [290000, 291000, 292000], "C": [280000, 500000, 510000]})
check("overlapping ranges -> no detectable difference", "A vs C: no detectable difference" in md)

# --- rule 2 (paper/iomix-check2-rule.md): effect present if A median <= 0.9 x 4936 = 4442 ---
# A 3,118 (check 1's value, outside rule 1's range) -> rule 2 interpretable; 5 runs per variant.
md = run({"A": [311800, 298000, 312600, 305000, 314000], "B": [297400, 294000, 297500, 296000, 299000],
          "C": [446300, 440900, 450800, 444000, 448000]}, ("--rule2",))
check("rule 2: header names the check-2 rule", "paper/iomix-check2-rule.md" in md and "--rule2" in md)
check("rule 2: A 3118 -> effect present", "1. Effect present: A median 3118 <= 4442" in md)
check("rule 2: A vs C differ", "A vs C: differ" in md)
check("rule 2: B like A -> no detectable difference", "A vs B: no detectable difference" in md)
# A at 4,500 (> 4,442) -> effect not present, nothing concluded.
md = run({"A": [450000, 452000, 448000, 451000, 449000], "B": [480000] * 5, "C": [490000] * 5}, ("--rule2",))
check("rule 2: A 4500 -> effect not present, nothing concluded",
      "effect not present in this session" in md and "A vs C" not in md)
# Without --rule2 the check-1 rule still applies to the same data (A 3,118 outside 2,741-3,052).
md = run({"A": [311800, 298000, 312600], "B": [297400, 294000, 297500], "C": [446300, 440900, 450800]})
check("rule 1 unchanged: A 3118 -> OUTSIDE", "OUTSIDE" in md and "paper/iomix-check-rule.md" in md)


# --- rule 3 (paper/e3-transport-rule.md): variants A, S, U, C; pilot gate on NET_RX/s and delivery ---
def make3(root: Path, i: int, v: str, iomix_ops: int, netrx_per_s: float, delivered: float = 1.0):
    make(root, i, v, iomix_ops, 0)
    d = root / f"{i:02d}-{v}"
    window = 600.0
    tp = {"S": "SHM", "U": "UDPv4"}.get(v, "default")
    (d / "run.env").write_text(f"variant={v}\nfastdds_builtin_transports={tp}\nstart_temp_mC=45000\n"
                               f"start_wall_ns=1000000000\nend_wall_ns={1000000000 + int(window * 1e9)}\n")
    n = int(netrx_per_s * window)
    for t, k in (("before", 0), ("after", n)):
        (d / f"softirqs-{t}.txt").write_text(f"   CPU0 CPU1\n NET_RX: {k} 0\n BLOCK: 1 0\n")
    if v != "C":
        loop_n, sink_n = 1000, int(1000 * delivered)
        (d / "ros2-loop.csv").write_text("cycle,deadline_ns,wake_ns,handoff_ns,warmup\n" + "0,0,0,0,0\n" * loop_n)
        (d / "ros2-sink.csv").write_text("sent_ns,recv_ns\n" + "0,0\n" * sink_n)


def run3(case: dict, extra: tuple = ("--rule3",)) -> tuple[str, int]:
    """case: variant -> list of (iomix_ops, netrx_per_s, delivered)."""
    with tempfile.TemporaryDirectory() as td:
        root = Path(td) / "iomix-check-test"; root.mkdir()
        ic.REPO = Path(td); (Path(td) / "data").mkdir(); (Path(td) / "data/derived").mkdir()
        i = 0
        for v, vals in case.items():
            for x in vals:
                i += 1; make3(root, i, v, *x)
        sys.argv = ["x", str(root), *extra]
        rc = ic.main()
        return (Path(td) / "data/derived/iomix-check-test.md").read_text(), rc


A5 = [(x, 23, 1.0) for x in (303600, 301400, 302000, 306100, 308300)]   # ~3,036 ops per CPU s
C5 = [(x, 0.7, 1.0) for x in (443400, 441700, 452000, 442000, 445000)]  # ~4,434
md, _ = run3({"A": A5, "S": [(x, 1, 1.0) for x in (440000, 442000, 445000, 439000, 441000)],
              "U": [(x, 1200, 1.0) for x in (302000, 304000, 305000, 300000, 303000)], "C": C5})
check("rule 3: header names the E3 rule", "paper/e3-transport-rule.md" in md and "--rule3" in md)
check("rule 3: S and U directories are read", "S: stress + ROS 2, shared memory only | 5" in md
      and "U: stress + ROS 2, UDPv4 only | 5" in md)
check("rule 3: effect present (A 3036 <= 4442)", "1. Effect present: A median 3036 <= 4442" in md)
check("rule 3: S above A, U like A -> network path implicated",
      "S above A and U like A" in md and "the UDP/network path is implicated" in md)
check("rule 3: C vs A reported", "C vs A (repeat of check 2): C above A" in md)
md, _ = run3({"A": A5, "S": [(x, 1, 1.0) for x in (302000, 303000, 304000, 300000, 305000)],
              "U": [(x, 1200, 1.0) for x in (301000, 302500, 306000, 299000, 304000)], "C": C5})
check("rule 3: S like A, U like A -> does not follow the transport", "does not follow the transport" in md)
md, _ = run3({"A": A5, "S": [(x, 1, 1.0) for x in (302000, 303000, 304000, 300000, 305000)],
              "U": [(x, 1200, 1.0) for x in (200000, 205000, 198000, 210000, 201000)], "C": C5})
check("rule 3: U below A, S like A -> network path adds", "U below A and S like A" in md)
md, _ = run3({"A": [(x, 23, 1.0) for x in (450000, 451000, 449000, 452000, 448000)],
              "S": [(440000, 1, 1.0)] * 5, "U": [(440000, 1200, 1.0)] * 5, "C": C5})
check("rule 3: A 4500 -> effect not present, nothing concluded",
      "effect not present in this session" in md and "S vs A" not in md)
# Pilot gate: one run per variant.
G = {"A": [(303600, 23, 1.0)], "C": [(443400, 0.7, 1.0)]}
md, rc = run3({**G, "S": [(440000, 1.0, 1.0)], "U": [(302000, 1200, 1.0)]}, ("--rule3", "--gate"))
check("gate: pass when S near C, U >> A, messages delivered", md.rstrip().endswith("GATE PASS (env)") and rc == 0)
md, rc = run3({**G, "S": [(300000, 23, 1.0)], "U": [(302000, 1200, 1.0)]}, ("--rule3", "--gate"))
check("gate: fail when S's NET_RX stays at A's level (switch ignored)", "1. S takes effect" in md and "FAIL" in md
      and rc == 3)
md, rc = run3({**G, "S": [(440000, 1.0, 1.0)], "U": [(302000, 100, 1.0)]}, ("--rule3", "--gate"))
check("gate: fail when U's NET_RX is not >= 10 x A", "2. U takes effect" in md and md.rstrip().endswith("GATE FAIL"))
md, rc = run3({**G, "S": [(440000, 1.0, 1.0)], "U": [(302000, 1200, 0.90)]}, ("--rule3", "--gate"))
check("gate: fail when U delivers < 99 % of messages", "3. Messages flow" in md and md.rstrip().endswith("GATE FAIL"))

# --- deviation E3-D1: methods xml (A, X, Y) and subnet (D, V, W); xml preferred ---
P2 = {"A": [(303600, 25, 1.0)], "D": [(303000, 30, 1.0)], "C": [(443400, 0.0, 1.0)]}
md, rc = run3({**P2, "X": [(303000, 0.5, 1.0)], "Y": [(300000, 1200, 1.0)],
               "V": [(303000, 0.5, 1.0)], "W": [(300000, 1500, 1.0)]}, ("--rule3", "--gate"))
check("E3-D1 gate: both methods pass -> xml chosen", md.rstrip().endswith("GATE PASS (xml)") and rc == 0
      and "Method subnet: pass" in md)
md, rc = run3({**P2, "X": [(303000, 25, 1.0)], "Y": [(300000, 25, 1.0)],
               "V": [(303000, 0.5, 1.0)], "W": [(300000, 1500, 1.0)]}, ("--rule3", "--gate"))
check("E3-D1 gate: xml ignored, subnet works -> subnet chosen", md.rstrip().endswith("GATE PASS (subnet)")
      and "Method xml: FAIL" in md)
md, rc = run3({**P2, "X": [(303000, 25, 1.0)], "Y": [(300000, 25, 1.0)],
               "V": [(303000, 30, 1.0)], "W": [(300000, 30, 1.0)]}, ("--rule3", "--gate"))
check("E3-D1 gate: neither works -> GATE FAIL, exit 3", md.rstrip().endswith("GATE FAIL") and rc == 3)
D5 = [(x, 30, 1.0) for x in (302000, 304000, 301000, 306000, 303000)]
md, _ = run3({"A": A5, "D": D5, "V": [(x, 0.5, 1.0) for x in (302000, 303000, 305000, 300000, 304000)],
              "W": [(x, 1500, 1.0) for x in (200000, 205000, 198000, 210000, 201000)], "C": C5},
             ("--rule3", "--method", "subnet"))
check("E3-D1 subnet: W below D, V like D -> network path adds", "W below D and V like D" in md
      and "--method subnet" in md)
check("E3-D1 subnet: D vs A reported descriptively", "D vs A (range alone, descriptive): D like A" in md)
md, _ = run3({"A": A5, "X": [(x, 0.5, 1.0) for x in (440000, 442000, 445000, 439000, 441000)],
              "Y": [(x, 1200, 1.0) for x in (302000, 304000, 305000, 300000, 303000)], "C": C5},
             ("--rule3", "--method", "xml"))
check("E3-D1 xml: X above A, Y like A -> network path implicated", "X above A and Y like A" in md)
# E3 part 2 (paper/e3-part2-rule.md): PREEMPT, subnet method, steps reported whether or not the slowdown is present.
P_A = [(x, 5, 1.0) for x in (490000, 492000, 495000, 489000, 491000)]     # ~4,910 > 4,442: absent
P_D = [(x, 5, 1.0) for x in (491000, 493000, 490000, 494000, 492000)]
P_C = [(x, 1, 1.0) for x in (500000, 502000, 499000, 503000, 501000)]
P_V = [(x, 0.5, 1.0) for x in (492000, 490000, 493000, 491000, 494000)]
P_W = [(x, 1050, 1.0) for x in (400000, 402000, 398000, 405000, 401000)]
md, rc = run3({"A": P_A, "D": P_D, "V": P_V, "W": P_W, "C": P_C},
              ("--rule3", "--method", "subnet", "--kernel", "preempt"))
check("part 2: header names the part 2 rule and flags", "paper/e3-part2-rule.md" in md and "--kernel preempt" in md)
check("part 2: gate passes on own data", "Method subnet: pass" in md)
check("part 2: A 4910 -> absent, and steps 2-3 still reported",
      "absent on PREEMPT (the expected result)" in md and "W vs D: differ" in md)
check("part 2: W below D, V like D -> UDP path costs, not RT-specific", "not specific to RT" in md)
check("part 2: C vs A reported", "C vs A on PREEMPT: C like A" in md)
check("part 2: no --part1 -> side-by-side not shown", "no --part1 directory given" in md)
md, _ = run3({"A": P_A, "D": P_D, "V": P_V, "W": [(x, 1050, 1.0) for x in (490000, 491000, 492000, 493000, 489000)],
              "C": P_C}, ("--rule3", "--method", "subnet", "--kernel", "preempt"))
check("part 2: V and W like D -> transport does not matter", "does not depend on the transport" in md)
md, _ = run3({"A": P_A, "D": P_D, "V": [(x, 30, 1.0) for x in (492000, 490000, 493000, 491000, 494000)],
              "W": P_W, "C": P_C}, ("--rule3", "--method", "subnet", "--kernel", "preempt"))
check("part 2: gate fails on own data -> no reading", "Gate failed on part 2's data" in md
      and "not specific to RT" not in md)
md, _ = run3({"A": [(x, 5, 1.0) for x in (300000, 302000, 301000, 303000, 299000)], "D": P_D, "V": P_V,
              "W": P_W, "C": P_C}, ("--rule3", "--method", "subnet", "--kernel", "preempt"))
check("part 2: A 3010 -> present on PREEMPT", "present on PREEMPT in this session" in md)
with tempfile.TemporaryDirectory() as td1:
    p1 = Path(td1) / "e3-main-part1"; p1.mkdir()
    for i, (v, x) in enumerate([("A", 300000), ("D", 301000), ("V", 302000), ("W", 250000), ("C", 450000)], 1):
        make3(p1, i, v, x, 5)
    md, _ = run3({"A": P_A, "D": P_D, "V": P_V, "W": P_W, "C": P_C},
                 ("--rule3", "--method", "subnet", "--kernel", "preempt", "--part1", str(p1)))
check("part 2: --part1 side-by-side is descriptive", "descriptive only" in md and "| A | 3000 (3000-3000) | 4910" in md)
try:
    sys.argv = ["x", "unused", "--rule3", "--kernel", "preempt"]
    ic.main(); refused = False
except SystemExit:
    refused = True
check("part 2: --kernel preempt without --method subnet is refused", refused)
print("FAILURES:", FAILS)
sys.exit(1 if FAILS else 0)
