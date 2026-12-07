"""Mocked test of deviation D3 in campaign.py (laptop side, no Pi contact):
every run of a block with "require_clear_flags" starts with all throttle flags clear (reboot if not),
and a VALID run whose manifest shows throttled_before != 0x0 is marked FLAGS_AT_START / INVALID.
Run: python harness/tests/test_clear_flags.py"""
import json
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import campaign  # noqa: E402

FAILS = 0


def check(name, ok):
    global FAILS
    print(("ok   " if ok else "FAIL ") + name)
    FAILS += not ok


class FakePi:
    """throttled_flags() answers from `flags` (one value per call); a reboot is recorded."""
    def __init__(self, flags):
        self.flags, self.reboots, self.calls = list(flags), 0, []

    def throttled_flags(self):
        return self.flags.pop(0)

    def ssh(self, cmd, check=True, retries=2, timeout=60):
        self.calls.append(cmd)
        if cmd == "uname -r":
            return "6.12.105-preempt-v2+"
        if "boot_id" in cmd:
            return f"boot-{self.reboots}"
        if "systemctl reboot" in cmd:
            self.reboots += 1
        if "pmic_read_adc EXT5V_V" in cmd:
            if getattr(self, "pmic_broken", False):
                return "VCHI initialization failed"
            return "\n".join(f"     EXT5V_V volt(24)={v:.8f}V" for v in
                             (5.10, 5.12, 5.09, 5.11, 5.13, 5.08, 5.12, 5.10, 5.11, 5.12))
        return ""

    def wait_new_boot(self, old, kernel):
        self.calls.append(f"wait {old} {kernel}")


def install(pi):
    campaign.throttled_flags = pi.throttled_flags
    campaign.ssh = pi.ssh
    campaign.wait_new_boot = pi.wait_new_boot
    campaign.log = lambda m: None


def main():
    K = "6.12.105-preempt-v2+"
    # ensure_clean_flags with the D3 mask
    pi = FakePi([0x0]); install(pi)
    campaign.ensure_clean_flags(K, campaign.ALL_FLAGS, "throttle flags", "the next run")
    check("clear flags: no reboot", pi.reboots == 0)
    pi = FakePi([0x50000, 0x0]); install(pi)
    campaign.ensure_clean_flags(K, campaign.ALL_FLAGS, "throttle flags", "the next run")
    check("sticky UV: one reboot", pi.reboots == 1)
    pi = FakePi([0x50000, 0x50000]); install(pi)
    try:
        campaign.ensure_clean_flags(K, campaign.ALL_FLAGS, "throttle flags", "the next run")
        check("still set after reboot raises", False)
    except RuntimeError as e:
        check("still set after reboot raises", "still set after reboot: 0x50000" in str(e))
    pi = FakePi([0x10000]); install(pi)   # UV has-occurred only (0x50000 also has bit 18, thermal)
    campaign.ensure_clean_thermal_flags(K)
    check("thermal-only mask ignores UV bits (old behaviour)", pi.reboots == 0)
    check("ALL_FLAGS covers UV now/occurred and thermal", campaign.ALL_FLAGS & 0x10001 == 0x10001
          and campaign.ALL_FLAGS & campaign.THERMAL_STICKY == campaign.THERMAL_STICKY)

    with tempfile.TemporaryDirectory() as td:
        td = Path(td)
        # flags_at_start_check
        for name, before, status, want_inv in (("a", "0x0", "VALID", False), ("b", "0x50000", "VALID", True),
                                               ("c", "", "VALID", True), ("d", "0x50000", "INVALID x", False)):
            d = td / name; d.mkdir()
            (d / "manifest.env").write_text(f"kernel={K}\n" + (f"throttled_before={before}\n" if before else ""))
            out = campaign.flags_at_start_check(d, status)
            if name == "d":
                check("non-VALID status unchanged, no marker", out == status and not (d / "FLAGS_AT_START").exists())
            else:
                check(f"throttled_before={before or 'missing'} -> {'INVALID' if want_inv else 'VALID'}",
                      out.startswith("INVALID throttle flags already set") == want_inv
                      and (d / "FLAGS_AT_START").exists() == want_inv)
        sys.path.insert(0, str(campaign.REPO / "analysis"))
        import derive
        (td / "b" / "STATUS").write_text("VALID\n")
        check("derive.run_status honours FLAGS_AT_START",
              derive.run_status(td / "b")[0] == "INVALID throttle flags already set at run start")

        # main(): the D3 check runs before EVERY run, and a failed reboot stops the block (exit 3)
        spec = td / "pilot-d3-test.json"
        spec.write_text(json.dumps({"block": "pilot-d3-test", "kernel": K, "conditions": ["cooled"],
                                    "reps": 3, "seed": 1, "logic_analyser": False, "require_clear_flags": True}))
        runs = []
        campaign.sync_pi_clock = lambda: 0.0
        campaign.run_one = lambda block, cond, run_id, *a: runs.append(run_id) or ("VALID" if len(runs) != 2 else
                                                                                  "INVALID under-voltage")
        pi = FakePi([0x0, 0x50005, 0x0, 0x50000, 0x0, 0x0]); install(pi)
        sys.argv = ["campaign.py", str(spec), "--dest", str(td / "raw")]
        rc = campaign.main()
        check("main: block completes", rc == 0)
        check("main: 4 attempts (one INVALID retried)", len(runs) == 4)
        check("main: rebooted before attempts 2 and 3", pi.reboots == 2)
        check("main: every flag reading consumed (checked before each run)", pi.flags == [])
        bl = [json.loads(l) for l in (td / "raw" / "pilot-d3-test" / "block-log.jsonl").read_text().splitlines()]
        check("main: 5 V logged before and after every run",
              len(bl) == 4 and all(e["ext5v_before"] == e["ext5v_after"] ==
                                   {"min": 5.08, "median": 5.11, "max": 5.13, "n": 10} for e in bl))
        check("main: 5 V read 2x per run", sum("pmic_read_adc EXT5V_V" in c for c in pi.calls) == 8)

        spec2 = td / "pilot-d3-stop.json"
        spec2.write_text(spec.read_text().replace("pilot-d3-test", "pilot-d3-stop"))
        runs.clear()
        pi = FakePi([0x0, 0x50000, 0x50000]); install(pi)
        sys.argv = ["campaign.py", str(spec2), "--dest", str(td / "raw")]
        campaign.run_one = lambda block, cond, run_id, *a: runs.append(run_id) or "VALID"
        rc = campaign.main()
        check("main: flags still set after reboot -> stop, exit 3", rc == 3 and len(runs) == 1)

        spec3 = td / "pilot-d3-off.json"
        spec3.write_text(spec.read_text().replace("pilot-d3-test", "pilot-d3-off").replace(
            '"require_clear_flags": true', '"require_clear_flags": false'))
        runs.clear()
        pi = FakePi([]); install(pi)
        sys.argv = ["campaign.py", str(spec3), "--dest", str(td / "raw")]
        rc = campaign.main()
        check("main: without require_clear_flags no flag check (old behaviour)", rc == 0 and len(runs) == 3)
    # read_ext5v: unreadable output is logged and returns None (never fatal)
    pi = FakePi([]); pi.pmic_broken = True; install(pi)
    check("read_ext5v: unreadable -> None", campaign.read_ext5v() is None)
    print("FAILURES:", FAILS)
    return 1 if FAILS else 0


if __name__ == "__main__":
    sys.exit(main())
