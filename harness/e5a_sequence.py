#!/usr/bin/env python3
"""E5a sequencer (paper/e5a-isolation-rule.md, AGREED 2026-12-02). Laptop side. Cooled runs, so
the block may run unattended (master plan); the user approved the rule and its sudo steps in chat.

    python harness/e5a_sequence.py pilot     # RT kernel; isolation on -> 1 tuned run; off -> 1 reference run; gate
    python harness/e5a_sequence.py main      # ABBA (A = reference, B = tuned), 5 VALID per sub-block
    python harness/e5a_sequence.py off       # default command line (no isolation), checked after the reboot
    python harness/e5a_sequence.py gate      # pilot gate from data/raw only (no Pi contact)

Sudo on the Pi (approved in chat): /opt/rtstudy/set-isolation.sh on|off, each followed by a reboot,
and the campaign's own sudo -n calls. After every reboot /proc/cmdline is checked: it must contain
both isolation tokens (on) or neither (off); anything else stops the step.

Unattended rule (as for the E2 cooled nights): if a sub-block stops on its attempt budget and every
non-VALID run of that block failed on the analyser capture, it is resumed once, only if sigrok sees
the analyser. Any other stop ends the sequence. Whenever the sequence ends, early or not, it sets the
command line back to the default (isolation off) and checks it.
"""
from __future__ import annotations

import json
import subprocess
import sys
from datetime import datetime
from pathlib import Path

from campaign import log, ssh, wait_new_boot
from chain import ensure_kernel

HERE = Path(__file__).resolve().parent
REPO = HERE.parent
RAW = REPO / "data" / "raw"
sys.path.insert(0, str(REPO / "analysis"))
import derive  # noqa: E402
import rtstats  # noqa: E402

RT = "6.12.105-rt-v2+"
TOKENS = ("isolcpus=domain,managed_irq,3", "irqaffinity=0-2")
SET_ISOLATION = "/opt/rtstudy/set-isolation.sh"
E5A_HARNESS = "/opt/rtstudy/harness-e5a"
ORDER = [("e5a-a-1", "A"), ("e5a-b-1", "B"), ("e5a-b-2", "B"), ("e5a-a-2", "A")]
# pilot-e5a-b-1 (2026-12-02) ran before amendment 1: its cyclictest had no CPU 3 thread. The
# tuned pilot was re-run as pilot-e5a-b-2 with the corrected harness-e5a; the reference pilot stands.
PILOT = [("pilot-e5a-b-2", "B"), ("pilot-e5a-a-1", "A")]
SIGROK = r"C:\Program Files\sigrok\sigrok-cli\sigrok-cli.exe"
GATE_MD = REPO / "data" / "derived" / "e5a-pilot-gate.md"


def isolation_of(cmdline: str) -> bool | None:
    """True if both tokens are on the command line, False if neither, None if only one."""
    words = cmdline.split()
    have = [t in words for t in TOKENS]
    if all(have):
        return True
    if not any(have) and not any(w.startswith(("isolcpus=", "irqaffinity=")) for w in words):
        return False
    return None


def run_dirs(block: str) -> list[Path]:
    root = RAW / block
    return sorted(p for p in root.iterdir() if p.is_dir()) if root.exists() else []


def manifest(d: Path) -> dict[str, str]:
    m = d / "manifest.env"
    return dict(l.split("=", 1) for l in m.read_text().splitlines() if "=" in l) if m.exists() else {}


def run_check(d: Path, arm: str) -> list[str]:
    """Problems with one VALID run's isolation state (empty list = fine). Arm B: tokens on the
    command line and no affinity error in the loop log. Arm A: no isolation on the command line."""
    probs = []
    # The rule's kernel-layer metric is cyclictest p99.99 on CPU 3 (both arms). Under isolcpus,
    # cyclictest -S only starts threads on the CPUs in its default affinity, so check the column.
    # Added 2026-12-02 after pilot-e5a-b-1 showed 3 columns.
    hist = d / "cyclictest-hist.txt"
    threads = rtstats.parse_cyclictest_hist(hist).threads if hist.exists() else 0
    if threads < 4:
        probs.append(f"{d.name}: cyclictest histogram has {threads} CPU columns; CPU 3 is not measured")
    iso = isolation_of(manifest(d).get("cmdline", ""))
    if arm == "B":
        if iso is not True:
            probs.append(f"{d.name}: command line lacks the isolation tokens")
        log_txt = (d / "ros2-loop.log").read_text(errors="replace") if (d / "ros2-loop.log").exists() else ""
        if "pthread_setaffinity_np" in log_txt:
            probs.append(f"{d.name}: the loop could not pin itself (affinity error in ros2-loop.log)")
    elif iso is not False:
        probs.append(f"{d.name}: reference run has isolation tokens on its command line")
    return probs


def pilot_gate() -> tuple[bool, list[str]]:
    """Gate 2: each pilot block has exactly one VALID run (complete capture is part of VALID),
    and that run passes run_check for its arm."""
    lines, ok = [], True
    for block, arm in PILOT:
        valid = [d for d in run_dirs(block) if derive.run_status(d)[0] == "VALID"]
        if len(valid) != 1:
            ok = False
            lines.append(f"{block}: {len(valid)} VALID runs (need 1)")
            continue
        probs = run_check(valid[0], arm)
        ok &= not probs
        lines.append(f"{block} (arm {arm}): {valid[0].name}: " + ("; ".join(probs) if probs else "OK"))
    return ok, lines


def write_gate() -> bool:
    ok, lines = pilot_gate()
    md = ["# E5a pilot gate (generated by harness/e5a_sequence.py; rule: paper/e5a-isolation-rule.md)", "",
          "Gate 2: one VALID run per arm (complete analyser capture), tuned run with the isolation tokens on its",
          "command line and no affinity error, reference run with no isolation on its command line, and both",
          "runs with a cyclictest histogram column for every CPU (amendment 1).", ""]
    md += [f"- {line}" for line in lines]
    md += ["", f"**Gate: {'PASS' if ok else 'FAIL'}.**"]
    GATE_MD.parent.mkdir(parents=True, exist_ok=True)
    GATE_MD.write_text("\n".join(md) + "\n", encoding="utf-8")
    print("\n".join(md))
    return ok


def pi_isolation() -> bool | None:
    return isolation_of(ssh("cat /proc/cmdline").strip())


def set_isolation(on: bool) -> None:
    mode = "on" if on else "off"
    kernel = ssh("uname -r").strip()
    boot_id = ssh("cat /proc/sys/kernel/random/boot_id").strip()
    log(f"setting isolation {mode} on {kernel}")
    log(ssh(f"sudo -n {SET_ISOLATION} {mode}", retries=0))
    try:
        ssh("sudo -n systemctl reboot", check=False, retries=0, timeout=20)  # never retried
    except RuntimeError:
        pass
    wait_new_boot(boot_id, kernel)
    got = pi_isolation()
    if got is not on:
        raise RuntimeError(f"after the reboot /proc/cmdline shows isolation={got}, wanted {on}")
    log(f"/proc/cmdline confirms isolation {mode}")


def ensure_isolation(on: bool) -> None:
    state = pi_isolation()
    if state is None:
        raise RuntimeError("/proc/cmdline has only part of the isolation tokens; refusing")
    if state is not on:
        set_isolation(on)


def campaign(block: str, arm: str) -> int:
    cmd = [sys.executable, str(HERE / "campaign.py"), str(HERE / "blocks" / f"{block}.json"), "--resume"]
    if arm == "B":
        cmd += ["--harness", E5A_HARNESS, "--params", str(HERE / "params-e5a.env")]
    return subprocess.run(cmd, cwd=REPO).returncode


def statuses(block: str) -> list[str]:
    p = RAW / block / "block-log.jsonl"
    return [json.loads(l)["status"] for l in p.read_text().splitlines() if l.strip()] if p.exists() else []


def analyser_only(block: str) -> bool:
    bad = [s for s in statuses(block) if s != "VALID"]
    return bool(bad) and all("analyser capture incomplete" in s for s in bad)


def analyser_seen() -> bool:
    try:
        out = subprocess.run([SIGROK, "--driver", "fx2lafw", "--scan"], capture_output=True, text=True, timeout=60).stdout
    except (OSError, subprocess.TimeoutExpired):
        return False
    return "fx2lafw" in out


def run_block(block: str, arm: str) -> int:
    rc = campaign(block, arm)
    log(f"{block} (arm {arm}): campaign.py exited {rc}")
    if rc == 1 and analyser_only(block):
        if analyser_seen():
            log(f"{block}: budget stop with analyser-only failures; resuming once")
            rc = campaign(block, arm)
            log(f"{block} (arm {arm}): resumed campaign.py exited {rc}")
        else:
            log(f"{block}: budget stop with analyser-only failures, but sigrok does not see the analyser; no resume")
    return rc


def finish(rc: int) -> int:
    try:
        ensure_isolation(False)
        log("command line back to the default (isolation off)")
    except RuntimeError as e:
        log(f"could not restore the default command line: {e}")
        return rc or 6
    return rc


def pilot() -> int:
    ensure_kernel(RT)
    for block, arm in PILOT:
        if any(derive.run_status(d)[0] == "VALID" for d in run_dirs(block)):
            log(f"pilot {block}: already has its VALID run; not repeated")
            continue
        ensure_isolation(arm == "B")
        rc = campaign(block, arm)
        log(f"pilot {block}: campaign.py exited {rc}")
        if rc != 0:
            return finish(rc)
    ok = write_gate()
    log(f"pilot gate: {'PASS' if ok else 'FAIL'}")
    return finish(0 if ok else 5)


def main_block() -> int:
    ok, _ = pilot_gate()
    if not ok:
        sys.exit("refusing: the E5a pilot gate did not pass")
    ensure_kernel(RT)
    for block, arm in ORDER:
        ensure_isolation(arm == "B")
        rc = run_block(block, arm)
        if rc != 0:
            log(f"E5a stopped at {block} (exit {rc})")
            return finish(rc)
    log("E5a main block complete")
    return finish(0)


def main(argv: list[str]) -> int:
    log(f"e5a_sequence {' '.join(argv)} ({datetime.now():%Y-%m-%d})")
    if argv == ["gate"]:
        return 0 if write_gate() else 5
    if argv == ["pilot"]:
        return pilot()
    if argv == ["main"]:
        return main_block()
    if argv == ["off"]:
        ensure_isolation(False)
        return 0
    print(__doc__)
    return 2


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
