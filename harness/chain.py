#!/usr/bin/env python3
"""Run campaign blocks one after another, switching the Pi's kernel between them.

    python3 harness/chain.py harness/blocks/A.json harness/blocks/B.json [--attended]

Before each block whose kernel differs from the one the Pi runs, calls
`sudo -n /opt/rtstudy/harness/switch-kernel.sh <model>` (it reboots the Pi; never retried) and
waits for a new boot with the block's kernel and sets the Pi clock from the laptop if it is off. Then runs campaign.py on the block
(default harness and params, as for any campaign block). Stops at the first block that does not
complete (campaign.py exit code != 0: safety stop, too many invalid runs, refusal, or a clean
stop requested with harness/STOP or --stop-by, exit 4).

Energy block (paper/energy-rule.md, rounds of three): pass --round-size 3. The chain then stops
only at round boundaries: before the first block of a round it stops cleanly (exit 4) if
harness/STOP_AT_ROUND exists, or if --stop-by is given and now + --round-minutes would pass it.
In round mode --stop-by is not forwarded to campaign.py, so a round is never cut by the clock;
harness/STOP still stops campaign.py at once (and so mid-round): use STOP_AT_ROUND instead.

Kernel switches happen only between blocks, never during a run. Each chain is approved in chat
like any block (CLAUDE.md: each campaign block is approved before it runs).
"""
from __future__ import annotations

import argparse
import json
from datetime import datetime, timedelta
import subprocess
import sys
from pathlib import Path

from campaign import log, ssh, wait_new_boot   # wait_new_boot also sets the Pi clock from the laptop

HERE = Path(__file__).resolve().parent
SWITCH = "/opt/rtstudy/harness/switch-kernel.sh"
ROUND_STOP = HERE / "STOP_AT_ROUND"
MODELS = {"6.12.105-rt-v2+": "rt", "6.12.105-preempt-v2+": "preempt", "6.12.105-voluntary-v2+": "voluntary",
          "6.6.78-rt51-e2+": "e2"}   # e2: paper/e2-patch-rule.md (K66)


def ensure_kernel(kernel: str) -> None:
    running = ssh("uname -r")
    if running == kernel:
        return
    if kernel not in MODELS:
        raise RuntimeError(f"not a study kernel: {kernel}")
    boot_id = ssh("cat /proc/sys/kernel/random/boot_id")
    log(f"switching kernel {running} -> {kernel}")
    try:
        ssh(f"sudo -n {SWITCH} {MODELS[kernel]}", check=False, retries=0, timeout=60)  # never retried
    except RuntimeError:
        pass  # the connection may drop as the Pi reboots
    wait_new_boot(boot_id, kernel)
    log(f"now on {kernel}")


def main(argv: list[str]) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("specs", nargs="+", type=Path)
    ap.add_argument("--attended", action="store_true", help="passed to campaign.py (required for throttled blocks)")
    ap.add_argument("--stop-by", metavar="HH:MM", help="passed to campaign.py: start no run that would end later")
    ap.add_argument("--harness", help="passed to campaign.py (E4: /opt/rtstudy/harness-e4-<limit>)")
    ap.add_argument("--params", type=Path, help="passed to campaign.py (E4: harness/params-e4-<limit>.env)")
    ap.add_argument("--round-size", type=int, default=0, help="energy block: stop only at round boundaries")
    ap.add_argument("--round-minutes", type=float, default=90.0,
                    help="round mode: start no round that would end after --stop-by (estimated length)")
    a = ap.parse_args(argv)
    blocks = [json.loads(p.read_text()) for p in a.specs]
    if a.round_size and len(blocks) % a.round_size:
        sys.exit(f"refusing: {len(blocks)} blocks is not a whole number of rounds of {a.round_size}")
    stop_by = None
    if a.stop_by:
        h, m = map(int, a.stop_by.split(":"))
        now = datetime.now()
        stop_by = now.replace(hour=h, minute=m, second=0, microsecond=0)
        if stop_by <= now:
            stop_by += timedelta(days=1)
    for b in blocks:
        if b["block"].startswith("pilot"):
            sys.exit(f"refusing: chain.py is for campaign blocks, not {b['block']}")
        if "throttled" in b["conditions"] and not a.attended:
            sys.exit(f"refusing: {b['block']} has throttled runs; pass --attended (user present)")
    for i, (spec, b) in enumerate(zip(a.specs, blocks)):
        if a.round_size and i % a.round_size == 0:
            if ROUND_STOP.exists():
                log(f"chain: {ROUND_STOP} present; stopped at the round boundary before {b['block']}")
                return 4
            if stop_by and datetime.now() + timedelta(minutes=a.round_minutes) > stop_by:
                log(f"chain: a round started now would end after {stop_by:%Y-%m-%d %H:%M}; stopped before {b['block']}")
                return 4
        try:
            ensure_kernel(b["kernel"])
        except RuntimeError as e:
            log(f"chain stopped before {b['block']}: {e}")
            return 3
        log(f"chain: starting {b['block']}")
        cmd = [sys.executable, str(HERE / "campaign.py"), str(spec), "--resume"] + (["--attended"] if a.attended else [])             + (["--stop-by", a.stop_by] if a.stop_by and not a.round_size else [])             + (["--harness", a.harness] if a.harness else [])             + (["--params", str(a.params)] if a.params else [])
        rc = subprocess.run(cmd).returncode
        log(f"chain: {b['block']} exited {rc}")
        if rc != 0:
            log("chain stopped")
            return rc
    log("chain complete")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
