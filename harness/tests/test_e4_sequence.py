"""Test of the E4 pilot gate (harness/e4_sequence.py gate_decision), no Pi contact.
Run: python harness/tests/test_e4_sequence.py"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import e4_sequence as e4  # noqa: E402

FAILS = 0


def check(name, ok):
    global FAILS
    print(("ok   " if ok else "FAIL ") + name)
    FAILS += not ok


V = "VALID"
I = "INVALID analyser capture incomplete"

p, c = e4.gate_decision({65: [(V, 1900.0), (V, 1950.0)], 60: [(V, 1500.0), (V, 1600.0)]})
check("both pass -> lowest limit (60) chosen", p == {65: True, 60: True} and c == 60)

p, c = e4.gate_decision({65: [(V, 1900.0), (V, 1950.0)], 60: [(V, 1500.0), (V, 2100.0)]})
check("60 fails on one run -> 65 chosen", p == {65: True, 60: False} and c == 65)

p, c = e4.gate_decision({65: [(V, 2185.0), (V, 2130.0)], 60: [(V, 2185.0), (V, 2185.0)]})
check("no limit below 2,000 MHz -> none chosen (E4 stops)", p == {65: False, 60: False} and c is None)

p, c = e4.gate_decision({65: [(V, 2000.0), (V, 2000.0)], 60: []})
check("exactly 2,000 MHz passes (at most); 60 without runs fails", p == {65: True, 60: False} and c == 65)

p, c = e4.gate_decision({65: [], 60: [(I, 1400.0), (V, 1500.0), (V, 1550.0)]})
check("INVALID runs are ignored; 2 VALID below the gate pass", p[60] and c == 60)

p, c = e4.gate_decision({65: [(V, 1900.0)], 60: [(V, 1500.0), (V, None)]})
check("one VALID run is not enough; an unknown clock fails", p == {65: False, 60: False} and c is None)

p, c = e4.gate_decision({65: [(V, 1900.0), (V, 1900.0), (V, 1900.0)], 60: []})
check("three VALID runs (more than the pilot's 2) -> not passed, investigate", p[65] is False and c is None)

check("pilot order is 65 then 60, gate 2,000 MHz", e4.LIMITS == (65, 60) and e4.GATE_MHZ == 2000.0)

print("FAILURES:", FAILS)
sys.exit(1 if FAILS else 0)
