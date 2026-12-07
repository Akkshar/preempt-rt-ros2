"""Laptop-side test of the E5a harness change (paper/e5a-isolation-rule.md), no Pi contact:
campaign.e5a_refusal, the E5a params file, and e5a_sequence's command-line parsing, per-run checks
and pilot gate (on temporary run folders).
Run: python harness/tests/test_e5a.py"""
import sys
import tempfile
from pathlib import Path

HARNESS = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(HARNESS))
import campaign  # noqa: E402
import e5a_sequence as e5  # noqa: E402

FAILS = 0


def check(name, ok):
    global FAILS
    print(("ok   " if ok else "FAIL ") + name)
    FAILS += not ok


P = campaign.load_params(HARNESS / "params.env")
P5 = campaign.load_params(HARNESS / "params-e5a.env")
D, H5 = campaign.PI_HARNESS, "/opt/rtstudy/harness-e5a"

# --- e5a_refusal (and e4_refusal's first check, which runs first in main) ------------------------
A, B = {"block": "e5a-a-1"}, {"block": "e5a-b-1", "loop_cpu": 3}
check("arm A, default harness and params: allowed", campaign.e5a_refusal(A, P, D) is None)
check("arm A with the E5a harness: refused", campaign.e5a_refusal(A, P, H5) is not None)
check("arm A with the E5a params: refused", campaign.e5a_refusal(A, P5, D) is not None)
check("arm B, E5a harness and params: allowed", campaign.e5a_refusal(B, P5, H5) is None)
check("arm B on the default harness: refused", campaign.e5a_refusal(B, P5, D) is not None)
check("arm B with the default params: refused", campaign.e5a_refusal(B, P, H5) is not None)
check("E5a pilot B, matching: allowed", campaign.e5a_refusal({"block": "pilot-e5a-b-1", "loop_cpu": 3}, P5, H5) is None)
check("other blocks are not E5a's business", campaign.e5a_refusal({"block": "e2-x"}, P, D) is None)
check("e4_refusal lets an e5a block use a non-default harness",
      campaign.e4_refusal(B, P5, H5) is None and campaign.e4_refusal({"block": "e2-x"}, P, H5) is not None)

# --- params file ---------------------------------------------------------------------------------
base = (HARNESS / "params.env").read_text().splitlines()
lines = (HARNESS / "params-e5a.env").read_text().splitlines()
check("params-e5a: first line is the E5a header", lines[0].startswith("# E5a "))
body = [l.replace('LOOP_CPU="3"', 'LOOP_CPU=""', 1) if l.startswith('LOOP_CPU="3"') else l for l in lines[1:]]
check("params-e5a: otherwise identical to params.env", body == base)
check("params-e5a: LOOP_CPU=3, still FROZEN", P5["LOOP_CPU"].strip('"') == "3" and P5["PARAMS_STATUS"] == "FROZEN")
check("params-e5a: every other parsed value equals params.env",
      all(P5.get(k) == P.get(k) for k in P if k != "LOOP_CPU") and set(P5) == set(P))

# --- isolation_of ----------------------------------------------------------------------------------
base_cmd = "console=tty1 root=/dev/nvme0n1p2 rootwait pcie_aspm=off fixrtc"
check("no tokens -> False", e5.isolation_of(base_cmd) is False)
check("both tokens -> True", e5.isolation_of(base_cmd + " isolcpus=domain,managed_irq,3 irqaffinity=0-2") is True)
check("one token -> None", e5.isolation_of(base_cmd + " isolcpus=domain,managed_irq,3") is None)
check("a different isolcpus -> None", e5.isolation_of(base_cmd + " isolcpus=2 irqaffinity=0-2") is None)


# --- run_check and pilot_gate on temporary run folders ------------------------------------------
def hist(cpus: int) -> str:
    rows = [f"{b:06d} " + " ".join("10" if b == 5 else "0" for _ in range(cpus)) for b in range(20)]
    return "\n".join(rows + ["# Total: " + " ".join("10" for _ in range(cpus)),
                             "# Max Latencies: " + " ".join("5" for _ in range(cpus)),
                             "# Histogram Overflows: " + " ".join("0" for _ in range(cpus))]) + "\n"


def make_run(root: Path, block: str, name: str, cmdline: str, status="VALID", looplog="", cpus=4):
    d = root / block / name
    d.mkdir(parents=True)
    (d / "STATUS").write_text(status + "\n")
    (d / "manifest.env").write_text(f"condition=cooled\ncmdline={cmdline}\n")
    (d / "ros2-loop.log").write_text(looplog)
    (d / "cyclictest-hist.txt").write_text(hist(cpus))
    return d


ON = base_cmd + " isolcpus=domain,managed_irq,3 irqaffinity=0-2"
PB, PA = e5.PILOT[0][0], e5.PILOT[1][0]
check("pilot order: tuned first, re-run block after amendment 1",
      [arm for _, arm in e5.PILOT] == ["B", "A"] and PB == "pilot-e5a-b-2")
with tempfile.TemporaryDirectory() as t:
    t = Path(t)
    e5.RAW = t
    b3 = make_run(t, "pilot-e5a-b-1", "b0", ON, cpus=3)
    check("run_check: tuned run with 3 cyclictest columns -> problem (CPU 3 not measured)",
          any("CPU 3 is not measured" in p for p in e5.run_check(b3, "B")))
    b = make_run(t, PB, "b1", ON)
    a = make_run(t, PA, "a1", base_cmd)
    check("run_check: tuned run with tokens, clean log -> OK", e5.run_check(b, "B") == [])
    check("run_check: reference run without tokens -> OK", e5.run_check(a, "A") == [])
    check("run_check: tuned run without tokens -> problem", e5.run_check(a, "B") != [])
    check("run_check: reference run with tokens -> problem", e5.run_check(b, "A") != [])
    ok, _ = e5.pilot_gate()
    check("pilot gate: both arms fine -> PASS", ok)
    (b / "ros2-loop.log").write_text("pthread_setaffinity_np(3): Invalid argument\n")
    ok, _ = e5.pilot_gate()
    check("pilot gate: affinity error in the tuned run -> FAIL", not ok)
    (b / "ros2-loop.log").write_text("")
    make_run(t, "pilot-e5a-a-1", "a2", base_cmd, status="INVALID analyser capture incomplete")
    ok, _ = e5.pilot_gate()
    check("pilot gate: an extra INVALID run is ignored -> PASS", ok)
    make_run(t, "pilot-e5a-a-1", "a3", base_cmd)
    ok, _ = e5.pilot_gate()
    check("pilot gate: two VALID reference runs -> FAIL (expected exactly one)", not ok)

check("ABBA order: A, B, B, A", [arm for _, arm in e5.ORDER] == ["A", "B", "B", "A"])

print("FAILURES:", FAILS)
sys.exit(1 if FAILS else 0)
