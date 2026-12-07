#!/usr/bin/env python3
"""Under-voltage check of the main campaign (baseline-* and campaign-* blocks), from each run's
manifest: throttled_before / throttled_after, under-voltage bits 0 (now) and 16 (has occurred).
Bit 16 is sticky for the whole boot, so a clear throttled_after means no under-voltage at any time
in that boot up to the end of the run. Written 2026-11-19 for paper/method.md limitation 2.
    python3 analysis/campaign_uv_check.py   -> data/derived/campaign-uv-check.txt"""
import glob
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO / "analysis"))
import derive  # noqa: E402

UV = 0x10001
counts: dict[str, dict[str, int]] = {}
flagged: list[str] = []
for m in sorted(glob.glob(str(REPO / "data/raw/campaign-*/*/manifest.env"))
                + glob.glob(str(REPO / "data/raw/baseline-*/*/manifest.env"))):
    d = Path(m).parent
    status, _ = derive.run_status(d)
    env = dict(l.strip().split("=", 1) for l in open(m) if "=" in l)
    c = counts.setdefault("VALID" if status == "VALID" else "not VALID",
                          {"runs": 0, "uv_before": 0, "uv_after": 0, "flags_missing": 0})
    c["runs"] += 1
    try:
        b, a = int(env["throttled_before"], 16), int(env["throttled_after"], 16)
    except (KeyError, ValueError):
        c["flags_missing"] += 1
        continue
    c["uv_before"] += bool(b & UV)
    c["uv_after"] += bool(a & UV)
    if (b | a) & UV:
        flagged.append(f"{d.name} before={env['throttled_before']} after={env['throttled_after']}")
lines = [f"{k}: {v}" for k, v in counts.items()] + ["runs with any under-voltage bit:"] + (flagged or ["none"])
out = REPO / "data/derived/campaign-uv-check.txt"
out.write_text("\n".join(lines) + "\n")
print("\n".join(lines))
