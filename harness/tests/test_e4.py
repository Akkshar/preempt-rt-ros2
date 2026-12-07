"""Laptop-side test of the E4 harness change (paper/e4-throttling-rule.md), no Pi contact:
  - campaign.e4_refusal: a non-default --harness only for pilot-*/e4-* blocks, and an E4 block's
    temp_limit_c must match the params file and the /opt/rtstudy/harness-e4-<limit> folder;
  - the E4 params files differ from params.env only in the header line and TEMP_LIMIT_C;
  - chain.py forwards --harness and --params to campaign.py (and adds nothing without them).
Run: python harness/tests/test_e4.py"""
import json
import sys
import tempfile
from pathlib import Path

HARNESS = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(HARNESS))
import campaign  # noqa: E402
import chain  # noqa: E402

FAILS = 0


def check(name, ok):
    global FAILS
    print(("ok   " if ok else "FAIL ") + name)
    FAILS += not ok


P70 = campaign.load_params(HARNESS / "params.env")
P65 = campaign.load_params(HARNESS / "params-e4-65.env")
P60 = campaign.load_params(HARNESS / "params-e4-60.env")
D = campaign.PI_HARNESS
H65, H60 = "/opt/rtstudy/harness-e4-65", "/opt/rtstudy/harness-e4-60"

# --- e4_refusal ----------------------------------------------------------------------------------
e2 = {"block": "e2-k612-throttled-2"}
check("campaign/E2 block, default harness: allowed", campaign.e4_refusal(e2, P70, D) is None)
check("campaign block with a non-default harness: refused", campaign.e4_refusal(e2, P70, H65) is not None)
check("old pilot with a non-default harness: still allowed",
      campaign.e4_refusal({"block": "pilot-x-1"}, P70, "/home/user/h") is None)
e4 = {"block": "e4-60-rt-1", "temp_limit_c": 60}
check("e4 block, matching params and folder: allowed", campaign.e4_refusal(e4, P60, H60) is None)
check("e4 block on the default harness: refused", campaign.e4_refusal(e4, P60, D) is not None)
check("e4 block with the 70 params: refused", campaign.e4_refusal(e4, P70, H60) is not None)
check("e4 block with the other limit's folder: refused", campaign.e4_refusal(e4, P60, H65) is not None)
check("e4 block with the other limit's params: refused", campaign.e4_refusal(e4, P65, H60) is not None)
check("e4 block without temp_limit_c: refused",
      campaign.e4_refusal({"block": "e4-60-rt-1"}, P60, H60) is not None)
pe4 = {"block": "pilot-e4-65-rt-1", "temp_limit_c": 65}
check("E4 pilot, matching: allowed", campaign.e4_refusal(pe4, P65, H65) is None)
check("E4 pilot with mismatched params: refused", campaign.e4_refusal(pe4, P60, H65) is not None)

# --- params files ----------------------------------------------------------------------------------
base = (HARNESS / "params.env").read_text().splitlines()
for lim in (65, 60):
    lines = (HARNESS / f"params-e4-{lim}.env").read_text().splitlines()
    check(f"params-e4-{lim}: first line is the E4 header", lines[0].startswith("# E4 "))
    body = [("TEMP_LIMIT_C=70" if x == f"TEMP_LIMIT_C={lim}" else x) for x in lines[1:]]
    check(f"params-e4-{lim}: otherwise identical to params.env", body == base)
    p = campaign.load_params(HARNESS / f"params-e4-{lim}.env")
    check(f"params-e4-{lim}: TEMP_LIMIT_C={lim}, still FROZEN",
          p.get("TEMP_LIMIT_C", "").strip('"') == str(lim) and p["PARAMS_STATUS"] == "FROZEN")
    same = all(p.get(k) == P70.get(k) for k in P70 if k != "TEMP_LIMIT_C")
    check(f"params-e4-{lim}: every other parsed value equals params.env", same and set(p) == set(P70))

# --- chain.py forwarding (campaign.py and the kernel switch mocked) ------------------------------
calls = []


class R:
    returncode = 0


chain.ensure_kernel = lambda k: None
chain.subprocess.run = lambda cmd, *a, **k: (calls.append(cmd), R())[1]
chain.log = lambda m: None
with tempfile.TemporaryDirectory() as t:
    spec = Path(t) / "e4-60-rt-1.json"
    spec.write_text(json.dumps({"block": "e4-60-rt-1", "kernel": "6.12.105-rt-v2+",
                                "conditions": ["throttled"], "temp_limit_c": 60}))
    rc = chain.main([str(spec), "--attended", "--harness", H60, "--params", str(HARNESS / "params-e4-60.env")])
    cmd = calls[-1]
    check("chain: exit 0", rc == 0)
    check("chain: forwards --harness", cmd[cmd.index("--harness") + 1] == H60 if "--harness" in cmd else False)
    check("chain: forwards --params",
          cmd[cmd.index("--params") + 1].endswith("params-e4-60.env") if "--params" in cmd else False)
    check("chain: still passes --attended and --resume", "--attended" in cmd and "--resume" in cmd)
    calls.clear()
    spec2 = Path(t) / "e2-x.json"
    spec2.write_text(json.dumps({"block": "e2-x", "kernel": "6.12.105-rt-v2+", "conditions": ["cooled"]}))
    chain.main([str(spec2)])
    check("chain: without them, no --harness/--params added",
          "--harness" not in calls[-1] and "--params" not in calls[-1])

print("FAILURES:", FAILS)
sys.exit(1 if FAILS else 0)
