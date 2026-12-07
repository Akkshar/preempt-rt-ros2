#!/usr/bin/env python3
"""Run one measurement block on the Pi from the laptop. Standard library only.

A block is one kernel and one or more thermal conditions, N valid runs each:

    python harness/campaign.py blocks/rt-cooled-1.json [--attended] [--dry-run]

Block spec (JSON):
    {"block": "rt-cooled-1", "kernel": "6.12.105-rt-v2+",
     "conditions": ["cooled"], "reps": 20, "seed": 1,
     "ambient_c": 27.5, "logic_analyser": true}

Rules this script enforces (CLAUDE.md hard rules):
  * Nothing extra runs on the Pi during a measurement. The script contacts the
    Pi only (a) to start a run, (b) while the Pi is still cooling down, before
    the measurement phases begin, and (c) after the computed end of the run.
    During phases 1-2 it is silent: no SSH, no ping. Since 2026-10-23 run.sh waits at READY
    for the laptop's go before it starts phase 1 (README: deviation D1), so failed polls can
    delay a run but no longer push a poll into a measurement.
  * Throttled runs need --attended (user present). Without it they are refused.
  * A temperature abort stops the whole block, not just the run.
  * Invalid runs are re-run (up to a cap) and kept on disk, never deleted.
  * The block itself must have been approved in chat before this is started.

Results land in data/raw/<block>/<run_id>/ with the Pi's SHA256SUMS verified.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import random
import re
import shlex
import shutil
import subprocess
import sys
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
PI = "user@172.16.99.10"
PI_HARNESS = "/opt/rtstudy/harness"
PI_RUNS = "/var/lib/rtstudy/runs"
# ConnectTimeout only covers connection setup. ServerAlive* detects a connection that
# stalls afterwards (one `uname -r` hung for 45 min on 2026-10-11); SSH_TIMEOUT_S is a
# hard cap on top.
SSH_OPTS = ["-o", "BatchMode=yes", "-o", "ConnectTimeout=10",
            "-o", "ServerAliveInterval=5", "-o", "ServerAliveCountMax=3"]
SSH_TIMEOUT_S = 60
SCP_TIMEOUT_S = 900
POLL_S = 30          # cool-down polling interval; must stay < GRACE_S in params.env
# Cool-down polls get a short hard cap and are never retried: a poll that hung for 60 s and
# was then retried reached the Pi 6 s after phase 1 had started (2026-10-21,
# pilot-templimit70-throttled-1). A failed poll is skipped; the loop polls again POLL_S later.
# Two consecutive failed polls must still end before the planned start (checked in run_one).
POLL_SSH_TIMEOUT_S = 20
# READY/go handshake (run.sh step 5, since 2026-10-23). The go command fixes phase 1 at least
# GO_LEAD_S after the moment the Pi writes the go file, so a go attempt whose answer is lost may be
# repeated only while a repeat still ends before that (GO_RETRY_GAP_S between attempts).
GO_LEAD_S = 60
GO_RETRY_GAP_S = 5
END_SLACK_S = 120    # added after the computed end of phase 2
LA_ARM_LEAD_S = 6    # arm the analyser this long before phase 1's stress ramp would end (~10 s pre-trigger)
MAX_ATTEMPT_FACTOR = 1.5
# Clean stop between runs (never during one): create this file, or pass --stop-by HH:MM.
STOP_FILE = REPO / "harness" / "STOP"
DEFAULT_RUN_S = 35 * 60   # expected run length until this block has timed one (throttled ~30 min)


def stop_reason(stop_by: datetime | None, run_s: list[float], now: datetime) -> str:
    """Why the block should stop before starting another run, or "" to go on. With stop_by, a run
    is started only if the longest run so far in this block (DEFAULT_RUN_S before the first one)
    would still end by then."""
    if STOP_FILE.exists():
        return f"stop file {STOP_FILE} present"
    if stop_by is not None:
        expect = max(run_s) if run_s else DEFAULT_RUN_S
        if now + timedelta(seconds=expect) > stop_by:
            return f"the next run (~{expect / 60:.0f} min) would end after {stop_by:%H:%M}"
    return ""


def parse_stop_by(hhmm: str | None, now: datetime) -> datetime | None:
    """Local wall time HH:MM; the next such time after now (tonight's 07:00 means tomorrow)."""
    if hhmm is None:
        return None
    t = datetime.strptime(hhmm, "%H:%M")
    at = now.replace(hour=t.hour, minute=t.minute, second=0, microsecond=0)
    return at if at > now else at + timedelta(days=1)


def e4_refusal(block: dict, params: dict[str, str], harness: str) -> str | None:
    """Harness/params/limit consistency (paper/e4-throttling-rule.md). A non-default --harness is
    allowed only for pilot-* and e4-* blocks. A block with "temp_limit_c" (every E4 block, pilot or
    main) must name the same limit as the params file and run from /opt/rtstudy/harness-e4-<limit>.
    An e4-* block must have "temp_limit_c". Returns the reason to refuse, or None."""
    name = block["block"]
    if harness != PI_HARNESS and not (name.startswith("pilot") or name.startswith("e4-") or name.startswith("e5a-")):
        return "a non-default --harness is only for pilot-*, e4-* and e5a-* blocks"
    lim = block.get("temp_limit_c")
    if name.startswith("e4-") and lim is None:
        return f"{name} has no temp_limit_c"
    if lim is None:
        return None
    if params.get("TEMP_LIMIT_C", "").strip('"') != str(lim):
        return f"{name} wants temp_limit_c={lim}, params file has TEMP_LIMIT_C={params.get('TEMP_LIMIT_C')}"
    if harness != f"/opt/rtstudy/harness-e4-{lim}":
        return f"{name} wants temp_limit_c={lim} but --harness is {harness} (expected /opt/rtstudy/harness-e4-{lim})"
    return None


E5A_HARNESS = "/opt/rtstudy/harness-e5a"


def e5a_refusal(block: dict, params: dict[str, str], harness: str) -> str | None:
    """E5a arms (paper/e5a-isolation-rule.md). For e5a-* and pilot-e5a-* blocks: a block with
    "loop_cpu" (arm B, tuned) must run from /opt/rtstudy/harness-e5a with a params file whose
    LOOP_CPU equals it; a block without it (arm A, reference) must use the default harness and an
    empty LOOP_CPU. Other blocks: None. Returns the reason to refuse, or None."""
    name = block["block"]
    if not (name.startswith("e5a-") or name.startswith("pilot-e5a-")):
        return None
    cpu = block.get("loop_cpu")
    p_cpu = params.get("LOOP_CPU", "").strip('"')
    if cpu is None:
        if harness != PI_HARNESS:
            return f"{name} is the reference arm (no loop_cpu) but --harness is {harness}"
        if p_cpu != "":
            return f"{name} is the reference arm but the params file has LOOP_CPU={p_cpu}"
        return None
    if p_cpu != str(cpu):
        return f"{name} wants loop_cpu={cpu}, params file has LOOP_CPU={p_cpu or 'empty'}"
    if harness != E5A_HARNESS:
        return f"{name} wants loop_cpu={cpu} but --harness is {harness} (expected {E5A_HARNESS})"
    return None


def load_params(path: Path) -> dict[str, str]:
    sys.path.insert(0, str(REPO / "analysis"))
    from rtstats import read_params  # one parser for params.env, shared with analysis
    return read_params(path)


def prior_runs(dest_root: Path) -> tuple[int, dict[str, int]]:
    """Run directories already pulled for this block, and VALID runs per condition, using the same
    effective status as the analysis (derive.run_status honours LA_INCOMPLETE/RULE1_VIOLATION)."""
    sys.path.insert(0, str(REPO / "analysis"))
    import derive
    import rtstats
    dirs = [p for p in dest_root.iterdir() if p.is_dir()] if dest_root.exists() else []
    valid: dict[str, int] = {}
    for d in dirs:
        status, _ = derive.run_status(d)
        cond = rtstats.read_env(d / "manifest.env").get("condition", "") if (d / "manifest.env").exists() else ""
        if status == "VALID" and cond:
            valid[cond] = valid.get(cond, 0) + 1
    return len(dirs), valid


def ssh(cmd: str, check: bool = True, retries: int = 2, timeout: int = SSH_TIMEOUT_S) -> str:
    """Run one command on the Pi. Read-only callers may retry; starting a run must pass
    retries=0 so it can never be issued twice."""
    for attempt in range(retries + 1):
        try:
            r = subprocess.run(["ssh", *SSH_OPTS, PI, cmd], capture_output=True, text=True,
                               timeout=timeout)
        except subprocess.TimeoutExpired:
            if attempt < retries:
                log(f"ssh timed out after {timeout} s, retrying: {cmd[:60]}")
                time.sleep(5)
                continue
            raise RuntimeError(f"ssh timed out after {timeout} s: {cmd}")
        if r.returncode == 255 and attempt < retries:  # connection-level failure
            log(f"ssh connection failed, retrying: {r.stderr.strip()[:80]}")
            time.sleep(5)
            continue
        if check and r.returncode != 0:
            raise RuntimeError(f"ssh failed ({r.returncode}): {cmd}\n{r.stderr.strip()}")
        return r.stdout.strip()
    raise AssertionError("unreachable")


def log(msg: str) -> None:
    print(f"{datetime.now().strftime('%H:%M:%S')} {msg}", flush=True)


THERMAL_STICKY = 0xE0000      # get_throttled bits 17-19: arm capped / throttled / soft limit "has occurred"
REBOOT_WAIT_S = 900
CLOCK_TOL_S = 2.0             # Pi clock may differ from the laptop's by this much before it is set


def pi_clock_offset(samples: int = 7) -> tuple[float, float]:
    """(Pi minus laptop clock, round trip) in seconds. One ssh session answers `samples` requests
    over stdin; the sample with the shortest round trip is used, so ssh connection set-up (~0.5-1 s)
    does not bias the result (a one-shot ssh call did, by up to half a second)."""
    p = subprocess.Popen(["ssh", *SSH_OPTS, PI, "while read -r _; do date +%s.%N; done"],
                         stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True, bufsize=1)
    best: tuple[float, float] | None = None
    try:
        for _ in range(samples):
            t0 = time.time()
            p.stdin.write("x\n")
            p.stdin.flush()
            line = p.stdout.readline()
            t1 = time.time()
            if not line:
                break
            cand = (float(line) - (t0 + t1) / 2, t1 - t0)
            if best is None or cand[1] < best[1]:
                best = cand
    finally:
        p.stdin.close()
        try:
            p.wait(timeout=20)
        except subprocess.TimeoutExpired:
            p.kill()
    if best is None:
        raise RuntimeError("could not read the Pi clock")
    return best


def sync_pi_clock() -> float:
    """Keep the Pi's wall clock usable without depending on the phone hotspot. The Pi has no
    battery-backed clock and reaches NTP only through the hotspot (2026-10-22: 17.5 min behind
    after a reboot without it). If the Pi is NTP-synchronised, its clock is left alone: NTP is the
    better reference (the laptop's Windows clock was itself ~1.35 s behind, 2026-10-22). Otherwise,
    if it is more than CLOCK_TOL_S off the laptop, it is set from the laptop (sudo -n date).
    Before a run only, never during one. Returns the Pi-minus-laptop offset that remains."""
    off, _ = pi_clock_offset()
    if abs(off) <= CLOCK_TOL_S:
        return off
    if ssh("timedatectl show -p NTPSynchronized --value", retries=0, timeout=20) == "yes":
        log(f"Pi clock {off:+.1f} s from the laptop, but the Pi is NTP-synchronised: left alone")
        return off
    # Relative correction computed on the Pi at the moment of setting, so ssh latency does not
    # enter it (an absolute `date -s @<laptop time>` landed ~0.8 s behind, 2026-10-22).
    ssh(f"sudo -n date -u -s @$(awk -v d={-off:.6f} -v n=$(date +%s.%N) 'BEGIN{{printf \"%.6f\", n+d}}')",
        retries=0, timeout=20)
    new, _ = pi_clock_offset()
    log(f"Pi clock was {off:+.1f} s off the laptop; set from the laptop, now {new:+.2f} s")
    if abs(new) > CLOCK_TOL_S:
        raise RuntimeError(f"Pi clock still {new:+.1f} s off after setting it")
    return new


def throttled_flags() -> int:
    out = ssh("sudo -n vcgencmd get_throttled")
    return int(out.split("=", 1)[1], 16)


def wait_new_boot(old_boot_id: str, kernel: str) -> None:
    """After a reboot: wait for a new boot of the expected kernel, then set the Pi's clock from the
    laptop if needed (no longer waits for NTP, which needs the phone hotspot)."""
    time.sleep(30)
    deadline = time.time() + REBOOT_WAIT_S
    while time.time() < deadline:
        try:
            out = ssh("cat /proc/sys/kernel/random/boot_id; uname -r",
                      check=False, retries=0, timeout=20).splitlines()
        except RuntimeError:
            out = []
        if len(out) == 2 and out[0] != old_boot_id:
            if out[1] != kernel:
                raise RuntimeError(f"after reboot the Pi runs {out[1]}, expected {kernel}")
            sync_pi_clock()
            return
        time.sleep(10)
    raise RuntimeError(f"Pi not back on {kernel} within {REBOOT_WAIT_S} s after reboot")


ALL_FLAGS = 0xF000F           # get_throttled bits 0-3 (now) and 16-19 (has occurred): every flag


def ensure_clean_flags(expected_kernel: str, mask: int = THERMAL_STICKY, what: str = "sticky thermal flags",
                       before: str = "the throttled run") -> None:
    """Reboot once if any flag in `mask` is set (only a reboot clears sticky bits, 2026-10-14);
    wait for a new boot of the expected kernel. Raises if a flag is still set after the reboot.
    Runs before a run starts, never during one."""
    flags = throttled_flags()
    if not flags & mask:
        return
    boot_id = ssh("cat /proc/sys/kernel/random/boot_id")
    log(f"{what} {flags:#x}: rebooting the Pi before {before}")
    try:
        ssh("sudo -n systemctl reboot", check=False, retries=0, timeout=20)  # never retried
    except RuntimeError:
        pass  # the connection may drop as the Pi goes down
    wait_new_boot(boot_id, expected_kernel)
    flags = throttled_flags()
    if flags & mask:
        raise RuntimeError(f"{what} still set after reboot: {flags:#x}")
    log(f"rebooted; flags {flags:#x}, kernel {expected_kernel}")


EXT5V_SAMPLES = 10


def read_ext5v(samples: int = EXT5V_SAMPLES) -> dict[str, float] | None:
    """Pi 5 V input (PMIC EXT5V_V) sampled `samples` times in one ssh call, ~0.1 s apart; logged
    before and after every run (added 2026-11-18 after the pogo-contact drift: EXT5V slid from
    5.12 V to 4.89 V over three days before under-voltage appeared). Only ever called outside a
    run's measured window. Returns {min, median, max, n} or None if it could not be read: a failed
    read is logged, never fatal."""
    try:
        out = ssh(f"for i in $(seq {samples}); do sudo -n vcgencmd pmic_read_adc EXT5V_V; sleep 0.1; done",
                  check=False, retries=1, timeout=30)
    except RuntimeError as e:
        log(f"5 V input not read: {e}")
        return None
    vals = sorted(float(m) for m in re.findall(r"EXT5V_V volt\(\d+\)=([0-9.]+)V", out))
    if not vals:
        log(f"5 V input not read: unexpected output {out.strip()[:80]!r}")
        return None
    return {"min": round(vals[0], 5), "median": round(vals[len(vals) // 2], 5),
            "max": round(vals[-1], 5), "n": len(vals)}


def ensure_clean_thermal_flags(expected_kernel: str) -> None:
    """Pre-heat needs the sticky thermal bits clear (2026-10-14)."""
    ensure_clean_flags(expected_kernel)


def flags_at_start_check(dest: Path, status: str) -> str:
    """D3 (2026-11-17): in a block with "require_clear_flags", a VALID run counts only if it began
    with throttled_before = 0x0. run.sh ignores sticky bits that were already set, so a run that
    starts with them set cannot show a new under-voltage event between watchdog samples. The Pi's
    STATUS stays as written; the laptop adds a FLAGS_AT_START marker (derive.run_status honours it)."""
    if status != "VALID":
        return status
    env = dict(l.strip().split("=", 1) for l in (dest / "manifest.env").read_text().splitlines() if "=" in l)
    before = env.get("throttled_before", "")
    try:
        clear = int(before, 16) == 0
    except ValueError:
        clear = False
    if clear:
        return status
    (dest / "FLAGS_AT_START").write_text(f"throttled_before={before or 'missing'}\n")
    return f"INVALID throttle flags already set at run start (throttled_before={before or 'missing'})"


def read_remote_env(run_id: str, retries: int = 2, timeout: int = SSH_TIMEOUT_S) -> dict[str, str]:
    out = ssh(f"cat {PI_RUNS}/{run_id}/manifest.env 2>/dev/null; "
              f"echo __STATUS=$(cat {PI_RUNS}/{run_id}/STATUS 2>/dev/null); "
              f"echo __NOW=$(date +%s)", check=False, retries=retries, timeout=timeout)
    env = {}
    for line in out.splitlines():
        if "=" in line:
            k, v = line.split("=", 1)
            env[k] = v
    return env


def go_command(run_id: str) -> str:
    """Shell run on the Pi (login user) that answers run.sh's READY. Idempotent: if the go file
    exists it only prints it, so a repeat can never move the start. It writes the go file
    (tmp + mv, atomic) only if the run is still waiting and the go lands well before run.sh's
    deadline, with phase 1 = max(earliest start, now + GO_LEAD_S). Prints `GO <planned_ns>
    <now_ns>` once the go file exists, else ENDED / NOREADY / TOOLATE (no go file written)."""
    return (f"f=/tmp/rtstudy-{run_id}.go; d={PI_RUNS}/{run_id}; "
            f'if [ ! -s "$f" ]; then '
            f'[ -e "$d/STATUS" ] && {{ echo ENDED; exit 0; }}; '
            f"r=$(sed -n 's/^phase1_earliest_wall_ns=//p' \"$d/manifest.env\"); "
            f"dl=$(sed -n 's/^go_deadline_wall_ns=//p' \"$d/manifest.env\"); "
            f'[ -n "$r" ] && [ -n "$dl" ] || {{ echo NOREADY; exit 0; }}; '
            f"n=$(date +%s%N); p=$((n + {GO_LEAD_S} * 1000000000)); "
            f'[ "$p" -lt "$r" ] && p=$r; '
            f'[ "$n" -lt $((dl - 15000000000)) ] || {{ echo TOOLATE; exit 0; }}; '
            f'echo "$p" > "$f.tmp" && mv -f "$f.tmp" "$f"; '
            f"fi; "
            f'echo "GO $(cat "$f") $(date +%s%N)"')


def send_go(run_id: str) -> tuple[int, int] | str:
    """Answer READY. Returns (planned_ns, pi_now_ns) from the Pi's clock once the go file exists;
    "WAIT" if the Pi answered without writing one (keep polling: run.sh never starts without it);
    "UNCONFIRMED" if no answer came back in time, so a go file may or may not exist and the laptop
    must stay silent for the longest possible run."""
    t_first = time.monotonic()
    while True:
        try:
            out = ssh(go_command(run_id), check=False, retries=0, timeout=POLL_SSH_TIMEOUT_S)
        except RuntimeError as e:
            out = ""
            log(f"{run_id}: go attempt failed ({str(e)[:60]})")
        parts = out.split()
        if len(parts) == 3 and parts[0] == "GO" and parts[1].isdigit() and parts[2].isdigit():
            return int(parts[1]), int(parts[2])
        if out in ("ENDED", "NOREADY", "TOOLATE"):
            log(f"{run_id}: go not given ({out})")
            return "WAIT"
        # The earliest start any attempt could have fixed is t_first + GO_LEAD_S; a repeat must
        # end (POLL_SSH_TIMEOUT_S cap) before it.
        if time.monotonic() + GO_RETRY_GAP_S + POLL_SSH_TIMEOUT_S >= t_first + GO_LEAD_S - GO_RETRY_GAP_S:
            return "UNCONFIRMED"
        time.sleep(GO_RETRY_GAP_S)


def start_logic_analyser(dest: Path, params: dict[str, str]) -> subprocess.Popen | None:
    """Arm sigrok-cli on the laptop. It waits for the first D0 edge, which the
    ROS 2 loop produces at the start of phase 2, then records a fixed window."""
    exe = shutil.which("sigrok-cli") or next(
        (str(p) for p in (Path(r"C:\Program Files\sigrok\sigrok-cli\sigrok-cli.exe"),
                          Path("/usr/bin/sigrok-cli")) if p.exists()), None)
    if not exe:
        raise RuntimeError("sigrok-cli not found (logic_analyser is enabled for this block)")
    seconds = int(params["PHASE_DURATION_S"]) + int(params["LA_MARGIN_S"])
    cmd = [exe, "--driver", "fx2lafw",
           "--config", f"samplerate={params['LA_SAMPLERATE']}",
           "--channels", params["LA_CHANNELS"],
           "--triggers", "D0=e",
           "--time", f"{seconds}s",
           # VCD stores only value changes (~1.2 M edges per 10 min at 1 kHz)
           # instead of every sample (~2.4 GB raw at 4 MHz).
           "--output-format", "vcd",
           "--output-file", str(dest / "logic.vcd")]
    (dest / "logic-cmd.txt").write_text(" ".join(shlex.quote(c) for c in cmd) + "\n")
    # High priority on Windows: with normal priority the host sometimes read the fx2lafw stream too
    # late and the capture aborted ("Device only sent N samples": 4 of 8 baseline runs on
    # 2026-10-21); with an external watcher raising it to High, 0 of the next 36 captures failed.
    # HIGH_PRIORITY_CLASS exists only on Windows; elsewhere the flag is 0.
    return subprocess.Popen(cmd, stdout=open(dest / "logic.log", "w"), stderr=subprocess.STDOUT,
                            creationflags=getattr(subprocess, "HIGH_PRIORITY_CLASS", 0))


def verify_checksums(run_dir: Path) -> list[str]:
    bad = []
    for line in (run_dir / "SHA256SUMS").read_text().splitlines():
        digest, name = line.split(maxsplit=1)
        p = run_dir / name.removeprefix("./")  # not lstrip: that would eat the dot of ".bench_done"
        if not p.exists() or hashlib.sha256(p.read_bytes()).hexdigest() != digest:
            bad.append(name)
    return bad


def run_one(block: dict, cond: str, run_id: str, params: dict[str, str],
            dest_root: Path, dry: bool, harness: str) -> str:
    phase_s = int(params["PHASE_DURATION_S"])
    if 2 * (POLL_S + POLL_SSH_TIMEOUT_S) >= int(params["GRACE_S"]):
        raise RuntimeError(f"GRACE_S={params['GRACE_S']} must exceed two failed polls, "
                           f"2 x (POLL_S {POLL_S} + POLL_SSH_TIMEOUT_S {POLL_SSH_TIMEOUT_S}) (hard rule 1)")
    ambient = "" if block.get("ambient_c") is None else str(block["ambient_c"])
    start_cmd = (f"sudo -n systemd-run --unit=rtrun-{run_id} --collect --quiet "
                 f"{harness}/run.sh {cond} {run_id} {ambient}").strip()
    dest = dest_root / run_id
    if dry:
        log(f"[dry-run] would start: {start_cmd}")
        return "DRYRUN"
    dest.mkdir(parents=True, exist_ok=False)

    # The analyser is armed late, ~LA_ARM_LEAD_S before phase 1 ends (phase 2's first GPIO
    # edge follows a few seconds later), not at run start: with up to 12+ min of pre-trigger
    # streaming, 2 of 6 captures aborted ("Device only sent N samples", 2026-10-11).
    la = None
    ssh(start_cmd, retries=0)  # never retried: a run must not be started twice
    log(f"{run_id}: started ({cond}); waiting for phase 1 to begin")

    def silent_until_end(planned_s: float, now_s: float, remaining: float) -> subprocess.Popen | None:
        """No Pi contact from here to the computed end of phase 2. Times are on the Pi's clock,
        from its last answer, so the laptop-Pi clock offset does not enter."""
        end_local = time.time() + remaining
        armed = None
        if block.get("logic_analyser"):
            ramp_s = int(params.get("RAMP_S", "0"))
            time.sleep(max(planned_s + phase_s + ramp_s - LA_ARM_LEAD_S - now_s, 0))
            armed = start_logic_analyser(dest, params)
            log(f"{run_id}: analyser armed")
        time.sleep(max(end_local - time.time(), 0))  # silent: no contact during phases 1-2
        return armed

    # (b) Cool-down + grace: the Pi is not measuring yet, polling is allowed.
    late_contact = False
    go_unconfirmed = False
    while True:
        time.sleep(POLL_S)
        try:
            env = read_remote_env(run_id, retries=0, timeout=POLL_SSH_TIMEOUT_S)
        except RuntimeError as e:
            log(f"{run_id}: cool-down poll failed, skipped ({str(e)[:60]})")
            continue
        if env.get("__STATUS"):
            break  # finished early (invalid start temperature, failure)
        if "ready_wall_ns" in env:
            # run.sh waits at READY until the go file exists (up to its own deadline), so failed
            # polls before this point cannot reach into a measurement.
            go = send_go(run_id)
            if go == "WAIT":
                continue
            if go == "UNCONFIRMED":
                # A go file may exist. Phase 1 then starts at most GRACE_S + GO_LEAD_S from now;
                # stay silent until the end of such a run, then collect whatever happened.
                go_unconfirmed = True
                quiet = int(params["GRACE_S"]) + GO_LEAD_S + 2 * phase_s + END_SLACK_S
                log(f"{run_id}: go not confirmed; silent for {quiet} s (analyser not armed)")
                time.sleep(quiet)
                break
            planned_ns, now_ns = go
            planned_s, now_s = planned_ns / 1e9, now_ns / 1e9
            remaining = planned_s + 2 * phase_s + END_SLACK_S - now_s
            log(f"{run_id}: go given; phase 1 starts in {planned_s - now_s:.0f} s "
                f"(grace {(planned_ns - int(env['ready_wall_ns'])) / 1e9:.0f} s); silent for {remaining:.0f} s")
            la = silent_until_end(planned_s, now_s, remaining)
            break
        if "phase1_planned_wall_ns" in env:
            # run.sh without the handshake (pilot harness copies older than 2026-10-23).
            planned_s = int(env["phase1_planned_wall_ns"]) // 1_000_000_000
            now_s = int(env["__NOW"])
            if now_s >= planned_s:  # should be impossible with POLL_S < GRACE_S
                late_contact = True
                (dest / "RULE1_VIOLATION").write_text(
                    f"laptop polled the Pi {now_s - planned_s} s after the planned measurement start\n")
            remaining = planned_s + 2 * phase_s + END_SLACK_S - now_s
            log(f"{run_id}: phase 1 starts in {planned_s - now_s} s; silent for {remaining} s")
            la = silent_until_end(planned_s, now_s, remaining)
            break

    # (c) After the computed end: wait for STATUS, then pull.
    for _ in range(30):
        env = read_remote_env(run_id)
        if env.get("__STATUS"):
            break
        time.sleep(POLL_S)
    status = env.get("__STATUS") or "UNKNOWN no STATUS file"

    la_problem = ""
    if la is not None:
        try:
            la.wait(timeout=30)
        except subprocess.TimeoutExpired:
            la.terminate()
            (dest / "logic.log").open("a").write("\nterminated by campaign.py (no trigger or overrun)\n")
            la_problem = "terminated (no trigger or still running)"
        # fx2lafw aborts its USB stream on a host-side overrun and sigrok-cli then prints
        # "Device only sent N samples." (seen 2026-10-11: 40.4 s of a 70 s window).
        log_txt = (dest / "logic.log").read_text(errors="replace")
        if not la_problem and (la.returncode != 0 or "only sent" in log_txt):
            la_problem = log_txt.strip().splitlines()[-1] if log_txt.strip() else f"exit {la.returncode}"
    elif block.get("logic_analyser"):
        la_problem = "analyser not armed (go not confirmed)" if go_unconfirmed else "analyser not armed"

    for attempt in range(3):  # idempotent: re-copying overwrites the same files
        try:
            r = subprocess.run(["scp", "-q", "-r", *SSH_OPTS, f"{PI}:{PI_RUNS}/{run_id}/.", str(dest)],
                               capture_output=True, text=True, timeout=SCP_TIMEOUT_S)
        except subprocess.TimeoutExpired:
            r = subprocess.CompletedProcess([], 1, "", f"timed out after {SCP_TIMEOUT_S} s")
        if r.returncode == 0:
            break
        log(f"{run_id}: scp attempt {attempt + 1} failed: {r.stderr.strip()[:80]}")
        time.sleep(10)
    if r.returncode != 0:
        raise RuntimeError(f"scp failed for {run_id}: {r.stderr.strip()}")
    bad = verify_checksums(dest)
    if bad:
        raise RuntimeError(f"{run_id}: checksum mismatch after pull: {bad}")
    if late_contact:
        status = f"INVALID laptop contacted the Pi during measurement (was: {status})"
    elif la_problem and status == "VALID":
        # Kernel and application layers are intact on disk, but every counted run must
        # carry all three layers, so this run is re-run.
        (dest / "LA_INCOMPLETE").write_text(la_problem + "\n")
        status = f"INVALID analyser capture incomplete ({la_problem})"
    elif block.get("require_clear_flags"):
        status = flags_at_start_check(dest, status)
    log(f"{run_id}: {status} (pulled, checksums OK)")
    return status


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("spec", type=Path)
    ap.add_argument("--attended", action="store_true", help="user is present (required for throttled runs)")
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("--harness", default=PI_HARNESS,
                    help="harness directory on the Pi (default: the deployed study harness)")
    ap.add_argument("--params", type=Path, default=REPO / "harness" / "params.env",
                    help="local copy of the params.env that the Pi-side harness uses")
    ap.add_argument("--dest", type=Path, default=REPO / "data" / "raw",
                    help="results root (default data/raw; dry runs go elsewhere)")
    ap.add_argument("--resume", action="store_true",
                    help="continue a block: count its VALID runs already on disk and run only the missing ones")
    ap.add_argument("--stop-by", metavar="HH:MM",
                    help="local time by which the block must be finished: no run is started that would end later")
    args = ap.parse_args()
    stop_by = parse_stop_by(args.stop_by, datetime.now())

    block = json.loads(args.spec.read_text())
    params = load_params(args.params)
    refusal = e4_refusal(block, params, args.harness) or e5a_refusal(block, params, args.harness)
    if refusal:
        sys.exit(f"refusing: {refusal}")
    conds = block["conditions"]
    if "throttled" in conds and not args.attended:
        sys.exit("refusing: throttled runs only while the user is present (--attended)")
    if params["PARAMS_STATUS"] != "FROZEN" and not block["block"].startswith("pilot"):
        sys.exit(f"refusing: params.env is {params['PARAMS_STATUS']}; only pilot-* blocks may run before freezing")

    kernel = ssh("uname -r")
    if kernel != block["kernel"]:
        sys.exit(f"refusing: Pi runs {kernel}, block wants {block['kernel']} (use switch-kernel.sh)")

    dest_root = args.dest / block["block"]
    n_prior, prior_valid = prior_runs(dest_root)
    if n_prior and not args.resume and not args.dry_run:
        sys.exit(f"refusing: {dest_root} already holds {n_prior} runs; use --resume to continue the block")
    if not args.dry_run:
        dest_root.mkdir(parents=True, exist_ok=True)
        (dest_root / "block.json").write_text(json.dumps(block, indent=2) + "\n")
    blog = dest_root / "block-log.jsonl"

    rng = random.Random(block.get("seed", 0) + n_prior)
    valid = {c: (prior_valid.get(c, 0) if args.resume else 0) for c in conds}
    if args.resume:
        log(f"resume: {n_prior} runs on disk, VALID so far: "
            + ", ".join(f"{c} {valid[c]}/{block['reps']}" for c in conds))
    attempts = 0
    remaining = sum(max(block["reps"] - valid[c], 0) for c in conds)
    max_attempts = int(remaining * MAX_ATTEMPT_FACTOR + 0.999)
    run_s: list[float] = []
    if stop_by:
        log(f"stop-by {stop_by:%Y-%m-%d %H:%M}")
    while any(valid[c] < block["reps"] for c in conds):
        why = stop_reason(stop_by, run_s, datetime.now())
        if why:
            log(f"stopping cleanly before the next run: {why}; resume later with --resume")
            log(f"progress: " + ", ".join(f"{c} {valid[c]}/{block['reps']}" for c in conds))
            return 4
        if attempts >= max_attempts:
            log(f"stopping: {attempts} attempts without reaching {block['reps']} valid runs per condition")
            return 1
        cond = rng.choice([c for c in conds if valid[c] < block["reps"]])
        attempts += 1
        t_run0 = time.time()
        if block.get("require_clear_flags") and not args.dry_run:
            # D3: every run starts with all throttle flags clear (reboot if any is set).
            try:
                ensure_clean_flags(block["kernel"], ALL_FLAGS, "throttle flags", "the next run")
            except RuntimeError as e:
                log(f"stopping: could not start a run with clear flags: {e}")
                return 3
        elif cond == "throttled" and params.get("PREHEAT_THROTTLED") == "1" and not args.dry_run:
            try:
                ensure_clean_thermal_flags(block["kernel"])
            except RuntimeError as e:
                log(f"stopping: could not prepare a throttled run: {e}")
                return 3
        clock_offset = None
        if not args.dry_run:
            try:
                clock_offset = sync_pi_clock()   # before the run starts; never during one
            except RuntimeError as e:
                log(f"stopping: could not check or set the Pi clock: {e}")
                return 3
        run_id = f"{block['block']}-{cond}-{n_prior + attempts:03d}-{datetime.now(timezone.utc):%Y%m%dT%H%M%SZ}"
        v_before = None if args.dry_run else read_ext5v()   # before the run starts; never during one
        if v_before:
            log(f"{run_id}: 5 V input before the run: min {v_before['min']:.3f} V, median {v_before['median']:.3f} V")
        status = run_one(block, cond, run_id, params, dest_root, args.dry_run, args.harness)
        run_s.append(time.time() - t_run0)   # includes the reboot and clock sync before it
        v_after = None if args.dry_run else read_ext5v()    # after the pull: the run has ended
        if v_after:
            log(f"{run_id}: 5 V input after the run: min {v_after['min']:.3f} V, median {v_after['median']:.3f} V")
        if not args.dry_run:
            with blog.open("a") as f:
                f.write(json.dumps({"run_id": run_id, "condition": cond, "status": status,
                                    "kernel": kernel, "time": datetime.now(timezone.utc).isoformat(),
                                    "pi_clock_offset_s": clock_offset,
                                    "ext5v_before": v_before, "ext5v_after": v_after}) + "\n")
        if status.startswith("ABORTED"):
            log(f"SAFETY STOP: {run_id} aborted ({status}). Block halted; check the hardware.")
            return 2
        if status == "VALID" or args.dry_run:
            valid[cond] += 1
        log(f"progress: " + ", ".join(f"{c} {valid[c]}/{block['reps']}" for c in conds))
    log("block complete")
    return 0


if __name__ == "__main__":
    sys.exit(main())
