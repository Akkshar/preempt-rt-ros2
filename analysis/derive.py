#!/usr/bin/env python3
"""Regenerate data/derived/runs.csv from data/raw/. One row per run.

    python3 analysis/derive.py            # all blocks
    python3 analysis/derive.py rt-cooled-1 pilot-1

Reads only data/raw/ (never writes there). Every run is listed, including
INVALID and ABORTED ones, with its STATUS, so nothing is dropped silently;
statistics across runs must filter on status == VALID.
"""
from __future__ import annotations

import csv
import sys
from pathlib import Path

import rtstats

REPO = Path(__file__).resolve().parent.parent
RAW = REPO / "data" / "raw"
DERIVED = REPO / "data" / "derived"


# Laptop-side invalidations written by campaign.py next to the Pi's files. The Pi's STATUS stays
# as recorded (data/raw is never edited), so the effective status must honour these markers
# (before 2026-10-22 derive.py read only STATUS and counted such runs as VALID).
CAMPAIGN_MARKERS = {
    "RULE1_VIOLATION": "INVALID laptop contacted the Pi during measurement",
    "LA_INCOMPLETE": "INVALID analyser capture incomplete",
    # D3 (2026-11-17): blocks with "require_clear_flags" count a run only if it began with
    # throttled_before = 0x0; otherwise a sticky under-voltage bit hides new events during the run.
    "FLAGS_AT_START": "INVALID throttle flags already set at run start",
}


def run_status(d: Path) -> tuple[str, str]:
    """(effective status, Pi status) of one run directory."""
    pi = (d / "STATUS").read_text().strip() if (d / "STATUS").exists() else "MISSING"
    for marker, reason in CAMPAIGN_MARKERS.items():
        if (d / marker).exists() and pi == "VALID":
            return reason, pi
    return pi, pi


def summarise_run(d: Path) -> dict[str, object]:
    row: dict[str, object] = {"block": d.parent.name, "run_id": d.name}
    row["status"], row["pi_status"] = run_status(d)
    env = rtstats.read_env(d / "manifest.env") if (d / "manifest.env").exists() else {}
    params = rtstats.read_params(d / "params.env") if (d / "params.env").exists() else {}
    for k in ("condition", "kernel", "ambient_C", "params_status", "params_sha256",
              "start_temp_mC", "cooldown_wait_s", "throttled_before", "throttled_after"):
        row[k] = env.get(k, "")
    phase_s = int(params.get("PHASE_DURATION_S") or 0)
    period_us = int(params.get("LOOP_PERIOD_US") or 0)
    settle_s = int(params.get("SETTLE_S") or 0)

    parts = [
        ("cyclictest-hist.txt", lambda: rtstats.cyclictest_summary(
            rtstats.parse_cyclictest_hist(d / "cyclictest-hist.txt"))),
        ("ros2-loop.csv", lambda: rtstats.ros2_summary(
            d / "ros2-loop.csv", d / "ros2-sink.csv", period_us)),
        ("logic.vcd", lambda: rtstats.logic_summary(d / "logic.vcd", period_us, settle_s)),
        ("watchdog.csv", lambda: rtstats.watchdog_summary(d / "watchdog.csv", env, phase_s)),
        ("stress-phase1.txt", lambda: rtstats.stress_summary(d / "stress-phase1.txt", "p1")),
        ("stress-phase2.txt", lambda: rtstats.stress_summary(d / "stress-phase2.txt", "p2")),
    ]
    for fname, fn in parts:
        if (d / fname).exists():
            try:
                row.update(fn())
            except Exception as e:  # recorded, not hidden
                row[f"error_{fname}"] = repr(e)
    return row


def main(argv: list[str]) -> int:
    """Blocks as arguments (default: all). `--out FILE` writes there instead of
    data/derived/runs.csv (e.g. data/derived/runs-e2.csv for one experiment's blocks)."""
    out = DERIVED / "runs.csv"
    blocks = list(argv)
    if "--out" in blocks:
        i = blocks.index("--out")
        out = Path(blocks[i + 1])
        del blocks[i:i + 2]
    dirs = [RAW / b for b in blocks] if blocks else sorted(p for p in RAW.iterdir() if p.is_dir())
    rows = []
    for b in dirs:
        for d in sorted(p for p in b.iterdir() if p.is_dir()):
            rows.append(summarise_run(d))
    if not rows:
        print("no runs found under", RAW)
        return 1
    out.parent.mkdir(parents=True, exist_ok=True)
    cols: list[str] = []
    for r in rows:
        cols += [k for k in r if k not in cols]
    with out.open("w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=cols)
        w.writeheader()
        w.writerows(rows)
    print(f"{len(rows)} runs -> {out}")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
