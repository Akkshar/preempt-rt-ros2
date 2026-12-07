"""Mocked end-to-end test of campaign.py's READY/go handshake on a virtual clock (laptop side).
Simulates run.sh's step 5 on a fake Pi and records every Pi contact; asserts that none overlaps
the measurement window [planned, planned + 2*phase]. Run: python harness/tests/test_handshake.py"""
import sys, tempfile, subprocess
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import campaign

PHASE = 600
OFFSET = 1234.5            # Pi clock minus laptop clock: must not matter


class Clock:
    def __init__(self): self.t = 0.0
    def sleep(self, s): self.t += max(s, 0)
    def monotonic(self): return self.t
    def time(self): return self.t


class FakePi:
    """run.sh as seen from the laptop. poll_fail / go_fail: sets of call indices that time out
    (20 s) - go_fail_after_write means the Pi wrote the go file but the answer was lost."""
    def __init__(self, clock, ready_at=1.0, poll_fail=(), go_fail=(), go_fail_after_write=(),
                 old_protocol=False):
        self.c, self.ready_at = clock, ready_at
        self.poll_fail, self.go_fail, self.go_fail_w = set(poll_fail), set(go_fail), set(go_fail_after_write)
        self.old = old_protocol
        self.planned = None        # Pi clock, seconds
        self.contacts = []         # (start, end) on the Pi clock
        self.npoll = self.ngo = 0
        self.status_at = None

    def pi_now(self): return self.c.t + OFFSET

    def _contact(self, dur):
        s = self.pi_now(); self.c.t += dur; self.contacts.append((s, self.pi_now()))

    def read_remote_env(self, run_id, retries=2, timeout=60):
        i = self.npoll; self.npoll += 1
        if i in self.poll_fail:
            self._contact(timeout); raise RuntimeError("ssh timed out after 20 s: cat ...")
        self._contact(0.3)
        env, now = {}, self.pi_now()
        ready = self.ready_at + OFFSET
        if self.old and now >= ready:
            self.planned = self.planned or ready + 150
            env["phase1_planned_wall_ns"] = str(int(self.planned * 1e9))
        elif now >= ready:
            env["ready_wall_ns"] = str(int(ready * 1e9))
            if self.planned:
                env["phase1_planned_wall_ns"] = str(int(self.planned * 1e9))
        if self.planned and now >= self.planned + 2 * PHASE + 30:
            env["__STATUS"] = "VALID"
        env["__NOW"] = str(int(now))
        return env

    def ssh(self, cmd, check=True, retries=2, timeout=60):
        assert cmd.startswith("f=/tmp/rtstudy-"), cmd   # only the go command goes through ssh here
        i = self.ngo; self.ngo += 1
        if i in self.go_fail:
            self._contact(timeout); raise RuntimeError("ssh timed out after 20 s")
        start = self.pi_now(); self.c.t += 0.5
        if self.planned is None:
            self.planned = max(self.ready_at + OFFSET + 150, start + 0.5 + campaign.GO_LEAD_S)
        if i in self.go_fail_w:
            self.c.t += timeout - 0.5; self.contacts.append((start, self.pi_now()))
            raise RuntimeError("ssh timed out after 20 s")
        self.contacts.append((start, self.pi_now()))
        return f"GO {int(self.planned * 1e9)} {int(self.pi_now() * 1e9)}"


def run_case(name, **kw):
    clock = Clock(); pi = FakePi(clock, **kw)
    campaign.time = clock                                    # sleep / monotonic / time
    campaign.read_remote_env = pi.read_remote_env
    campaign.ssh = lambda cmd, **k: None if "systemd-run" in cmd else pi.ssh(cmd, **k)
    campaign.log = lambda m: None
    armed = []
    class LA:
        returncode = 0
        def wait(self, timeout=None): pass
    def fake_la(dest, params):
        armed.append(pi.pi_now()); (dest / "logic.log").write_text("ok\n"); return LA()
    campaign.start_logic_analyser = fake_la
    campaign.subprocess.run = lambda *a, **k: subprocess.CompletedProcess([], 0, "", "")
    campaign.verify_checksums = lambda d: []
    params = {"PHASE_DURATION_S": str(PHASE), "GRACE_S": "150", "RAMP_S": "2"}
    with tempfile.TemporaryDirectory() as tmp:
        dest = Path(tmp)
        status = campaign.run_one({"logic_analyser": True}, "cooled", "r1", params, dest, False,
                                  "/opt/rtstudy/harness")
        markers = sorted(p.name for p in dest.joinpath("r1").iterdir() if p.name.isupper())
    lo, hi = pi.planned, pi.planned + 2 * PHASE
    bad = [(s, e) for s, e in pi.contacts if s < hi and e > lo]
    grace = pi.planned - (pi.ready_at + OFFSET)
    ok = not bad
    print(f"{'ok  ' if ok else 'FAIL'} {name}: status={status!r} grace={grace:.1f}s "
          f"contacts={len(pi.contacts)} in-measurement={len(bad)} markers={markers} "
          f"armed_rel_p1={[round(a - lo, 1) for a in armed]}")
    return ok, status, grace, markers, armed, lo


results = []
ok, st, g, m, a, lo = run_case("normal (all polls fine)")
results.append(ok and st == "VALID" and abs(g - 150) < 1e-6 and a and abs(a[0] - (lo + PHASE + 2 - 6)) < 1)
ok, st, g, m, a, lo = run_case("run-8 pattern: 3 failed polls after start", poll_fail={0, 1, 2})
results.append(ok and st == "VALID" and g > 150)
ok, st, g, m, a, lo = run_case("5 failed polls", poll_fail={0, 1, 2, 3, 4})
results.append(ok and st == "VALID")
ok, st, g, m, a, lo = run_case("go answer lost once, retry confirms", go_fail_after_write={0})
results.append(ok and st == "VALID")
ok, st, g, m, a, lo = run_case("go attempt times out before reaching Pi, retry", go_fail={0})
results.append(ok and st == "VALID")
ok, st, g, m, a, lo = run_case("go never confirmed (Pi wrote it)", go_fail_after_write={0, 1, 2, 3, 4})
results.append(ok and st.startswith("INVALID analyser") and m == ["LA_INCOMPLETE"] and not a)
ok, st, g, m, a, lo = run_case("old run.sh protocol fallback", old_protocol=True)
results.append(ok and st == "VALID")
# Expected to report contacts inside the measurement (the old protocol's failure, run 8); the
# check below passes only if the old fallback still detects and marks it.
ok, st, g, m, a, lo = run_case("old protocol + run-8 pattern (EXPECTED in-measurement contact)", old_protocol=True,
                               poll_fail={0, 1, 2, 3, 4})
results.append(st.startswith("INVALID laptop contacted") and m == ["RULE1_VIOLATION"])
print("ALL CAMPAIGN HANDSHAKE TESTS PASSED" if all(results) else f"FAILED: {results}")
sys.exit(0 if all(results) else 1)
