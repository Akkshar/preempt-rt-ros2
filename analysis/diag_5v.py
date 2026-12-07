#!/usr/bin/env python3
"""Summarise a diag-5v.sh capture (data/raw/ups-hat/<dir>/diag-5v.csv) per phase.
    python3 analysis/diag_5v.py data/raw/ups-hat/2026-11-17_diag-5v-baseline"""
import csv, statistics, sys
from pathlib import Path

d = Path(sys.argv[1])
rows = [r for r in csv.DictReader((d / "diag-5v.csv").open()) if r["ext5v_V"]]
T = (lambda r: float(r["up_s"])) if "up_s" in rows[0] else (lambda r: int(r["t_wall_ns"]) / 1e9)
t0 = T(rows[0])
print(f"{d.name}: {len(rows)} samples over {(T(rows[-1]) - t0):.0f} s "
      f"({len(rows) / ((T(rows[-1]) - t0)):.1f} Hz)")
print("phase  n      EXT5V min / p1 / median / max (V)      UV-now %  capped(<2400MHz) %  temp max C  fan max")
for ph in ("idle1", "load", "idle2"):
    rs = [r for r in rows if r["phase"] == ph]
    if not rs:
        continue
    v = sorted(float(r["ext5v_V"]) for r in rs)
    uv = sum(1 for r in rs if int(r["throttled"], 16) & 1)
    cap = sum(1 for r in rs if int(r["arm_khz"]) < 2400000)
    print(f"{ph:6s} {len(rs):6d}  {v[0]:.3f} / {v[len(v) // 100]:.3f} / {statistics.median(v):.3f} / {v[-1]:.3f}"
          f"        {100 * uv / len(rs):5.1f}     {100 * cap / len(rs):5.1f}            "
          f"{max(int(r['temp_mC']) for r in rs) / 1000:.1f}       {max(r['fan_state'] for r in rs)}")
# EXT5V when UV-now is set vs not
for lab, sel in (("UV-now set", lambda r: int(r["throttled"], 16) & 1), ("UV-now clear", lambda r: not int(r["throttled"], 16) & 1)):
    v = [float(r["ext5v_V"]) for r in rows if sel(r)]
    if v:
        print(f"{lab:12s}: n={len(v)} EXT5V min {min(v):.3f} median {statistics.median(v):.3f} max {max(v):.3f}")
