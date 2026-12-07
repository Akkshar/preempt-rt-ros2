#!/usr/bin/env python3
"""Fan speed per run at the pinned fan state (cooled condition). Standard library only.

    python3 analysis/fan_levels.py                 # baseline + all campaign cooled blocks
    python3 analysis/fan_levels.py blockA blockB

Cooled runs pin cooling_device0 at state 4, yet the fan was seen at two speed levels, about
8,200 and about 8,800 RPM (watchdog logs, Night 3, 2026-10-24). For every run this reports, over
the measured phases only (phase 1 start to phase 2 end, as rtstats.watchdog_summary): the median
fan RPM, the share of samples at or above SPLIT_RPM, and the median and maximum SoC temperature.
Writes data/derived/fan-levels.csv. Descriptive only: SPLIT_RPM was chosen after looking at the
Night 3 logs (the gap between the two levels), and nothing here decides validity.
"""
from __future__ import annotations

import csv
import statistics
import sys
from pathlib import Path

import derive
import rtstats

REPO = Path(__file__).resolve().parent.parent
RAW = REPO / "data" / "raw"
DERIVED = REPO / "data" / "derived"
SPLIT_RPM = 8500
FAN_STATE = "4"


def run_row(d: Path) -> dict[str, object]:
    env = rtstats.read_env(d / "manifest.env")
    status, _ = derive.run_status(d)
    row: dict[str, object] = {"block": d.parent.name, "run_id": d.name, "status": status,
                              "condition": env.get("condition", "")}
    if "phase1_start_wall_ns" not in env or not (d / "watchdog.csv").exists():
        return row
    p1 = int(env["phase1_start_wall_ns"])
    end = int(env.get("phase2_end_wall_ns", 0)) or None
    rows = [r for r in csv.DictReader((d / "watchdog.csv").open())
            if r.get("t_wall_ns", "").isdigit() and int(r["t_wall_ns"]) >= p1
            and (end is None or int(r["t_wall_ns"]) <= end) and r.get("fan_state") == FAN_STATE]
    # fan_rpm 0 or a few RPM is a missed tachometer read, not a speed; keep plausible values only.
    rpm = [int(r["fan_rpm"]) for r in rows if r["fan_rpm"].isdigit() and int(r["fan_rpm"]) > 1000]
    temp = [int(r["temp_mC"]) / 1000 for r in rows if r["temp_mC"].lstrip("-").isdigit()]
    if not rpm:
        return row
    row.update({"samples": len(rpm), "rpm_median": statistics.median(rpm),
                "share_ge_split": round(sum(x >= SPLIT_RPM for x in rpm) / len(rpm), 3),
                "temp_median_C": statistics.median(temp) if temp else "",
                "temp_max_C": max(temp) if temp else ""})
    return row


def main(blocks: list[str]) -> int:
    if not blocks:
        blocks = sorted(p.name for p in RAW.iterdir() if p.is_dir()
                        and (p.name == "baseline-rt-cooled-1"
                             or (p.name.startswith("campaign-") and "-cooled-" in p.name)))
    rows = []
    for b in blocks:
        for d in sorted(p for p in (RAW / b).iterdir() if p.is_dir() and (p / "manifest.env").exists()):
            rows.append(run_row(d))
    DERIVED.mkdir(parents=True, exist_ok=True)
    out = DERIVED / "fan-levels.csv"
    keys = ["block", "run_id", "status", "condition", "samples", "rpm_median", "share_ge_split",
            "temp_median_C", "temp_max_C"]
    with out.open("w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=keys)
        w.writeheader()
        w.writerows(rows)
    print(f"wrote {out} ({len(rows)} runs, split {SPLIT_RPM} RPM)")
    for r in rows:
        if "rpm_median" in r:
            print(f"{r['block']:28} {r['run_id'][-24:-17]:>4} {r['status'][:7]:7} rpm {r['rpm_median']:6.0f} "
                  f">= {SPLIT_RPM}: {100 * r['share_ge_split']:3.0f} %  temp median {r['temp_median_C']:.1f} max {r['temp_max_C']:.1f}")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
