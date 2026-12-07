#!/usr/bin/env python3
"""Exploratory breakdown of stress-ng throughput (for the RQ2 iomix finding). NOT a gated comparison:
it describes, per kernel x condition x phase x stressor, how bogo-ops/s (real time) splits into
CPU time received and work per CPU second:

    bogo_ops / real_s  =  (usr_s + sys_s) / real_s   x   bogo_ops / (usr_s + sys_s)
       throughput          CPU share received            ops per CPU second

plus the system-time fraction sys_s / (usr_s + sys_s). Medians and ranges of per-run values over
the VALID campaign runs (campaign-* blocks; baseline excluded so each cell is the 20-run
configuration). Written 2026-11-19, after the iomix difference was found, to see where it sits.

    python3 analysis/stress_breakdown.py   -> data/derived/stress-breakdown.csv, stress-breakdown.md
    python3 analysis/stress_breakdown.py --set e2   -> data/derived/e2-stress-breakdown.csv, .md
    python3 analysis/stress_breakdown.py --set x86  -> data/derived/x86-stress-breakdown.csv, .md

`--set e2` (added 2026-11-30): the same breakdown over the VALID runs of the counted E2 blocks
(e2-<k612|k66>-<cooled|throttled>-<n>; pilots excluded), kernels K612 and K66. The E2 rule lists
"iomix operations per CPU second (E3's metric)" among its descriptive measures. Descriptive only.
"""
from __future__ import annotations

import csv
import glob
import re
import statistics
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO / "analysis"))
import derive  # noqa: E402

KERNEL = {"6.12.105-voluntary-v2+": "VOLUNTARY", "6.12.105-preempt-v2+": "PREEMPT", "6.12.105-rt-v2+": "PREEMPT_RT"}
ROW = re.compile(r"metrc: \[\d+\]\s+(cpu|vm|iomix)\s+(\d+)\s+([\d.]+)\s+([\d.]+)\s+([\d.]+)\s+([\d.]+)")


def parse(p: Path) -> dict[str, dict[str, float]]:
    out = {}
    for line in p.read_text(errors="replace").splitlines():
        m = ROW.search(line)
        if m:
            ops, real, usr, sys_ = (float(m[i]) for i in range(2, 6))
            out[m[1]] = {"ops": ops, "real_s": real, "usr_s": usr, "sys_s": sys_}
    return out


E2_BLOCK = re.compile(r"e2-(k612|k66)-(cooled|throttled)-\d+")
E2_KERNEL = {"6.12.105-rt-v2+": "K612", "6.6.78-rt51-e2+": "K66"}


X86_RUNS = REPO / "data/raw/x86-e1-2026-11-29/x86-sequence-20261129T153840/runs"
X86_LABEL = {"voluntary": "VOLUNTARY", "preempt": "PREEMPT", "rt": "PREEMPT_RT"}


def selected_runs(which: str) -> list[tuple[Path, str, str]]:
    """(run dir, kernel label, condition) of the runs a set covers.
    campaign: VALID campaign-* runs. e2: VALID runs of counted E2 blocks whose kernel matches the
    block. x86: the VALID runs listed in data/derived/x86-runs.csv (x86_compare.py; all 10 rounds
    counted), condition "as-shipped"."""
    out = []
    if which == "x86":
        for r in csv.DictReader((REPO / "data/derived/x86-runs.csv").open()):
            if r["status"] == "VALID":
                out.append((X86_RUNS / r["run_id"], X86_LABEL[r["model"]], "as-shipped"))
        return out
    pattern = "data/raw/e2-*/*/manifest.env" if which == "e2" else "data/raw/campaign-*/*/manifest.env"
    for m in sorted(glob.glob(str(REPO / pattern))):
        d = Path(m).parent
        if which == "e2" and not E2_BLOCK.fullmatch(d.parent.name):
            continue
        if derive.run_status(d)[0] != "VALID":
            continue
        env = dict(l.strip().split("=", 1) for l in open(m) if "=" in l)
        if which == "e2" and E2_KERNEL.get(env.get("kernel", "")) != d.parent.name.split("-")[1].upper():
            print(f"skip {d.parent.name}/{d.name}: kernel {env.get('kernel')} does not match the block", file=sys.stderr)
            continue
        kmap = E2_KERNEL if which == "e2" else KERNEL
        out.append((d, kmap.get(env.get("kernel", ""), env.get("kernel", "")), env.get("condition", "")))
    return out


def main(argv: list[str] | None = None) -> int:
    argv = sys.argv[1:] if argv is None else argv
    which = argv[1] if argv[:1] == ["--set"] and len(argv) == 2 else ("campaign" if not argv else "")
    if which not in ("campaign", "e2", "x86"):
        print("usage: stress_breakdown.py [--set e2|x86]", file=sys.stderr)
        return 2
    e2 = which == "e2"
    kernels = ("K612", "K66") if e2 else ("VOLUNTARY", "PREEMPT", "PREEMPT_RT")
    conds = ("as-shipped",) if which == "x86" else ("cooled", "throttled")
    rows = []
    for d, label, condition in selected_runs(which):
        for ph in (1, 2):
            f = d / f"stress-phase{ph}.txt"
            if not f.exists():
                continue
            for st, v in parse(f).items():
                cpu = v["usr_s"] + v["sys_s"]
                rows.append({"run_id": d.name, "kernel": label,
                             "condition": condition, "phase": ph, "stressor": st,
                             "bogo_ops": v["ops"], "real_s": v["real_s"], "usr_s": v["usr_s"], "sys_s": v["sys_s"],
                             "ops_per_real_s": v["ops"] / v["real_s"],
                             "cpu_share": cpu / v["real_s"],
                             "ops_per_cpu_s": v["ops"] / cpu if cpu else None,
                             "sys_frac": v["sys_s"] / cpu if cpu else None})
    prefix = "" if which == "campaign" else f"{which}-"
    out_csv = REPO / f"data/derived/{prefix}stress-breakdown.csv"
    with out_csv.open("w", newline="") as fh:
        w = csv.DictWriter(fh, fieldnames=list(rows[0]))
        w.writeheader()
        w.writerows(rows)

    def cell(vals: list[float], spec: str) -> str:
        vals = sorted(vals)
        return f"{statistics.median(vals):{spec}} ({vals[0]:{spec}}-{vals[-1]:{spec}})"

    if e2:
        L = ["# E2 stress-ng throughput breakdown (descriptive, not gated)", "",
             "Script: `analysis/stress_breakdown.py --set e2` (2026-11-30; E2 rule, descriptive measures).",
             "Per-run values from VALID runs of the counted E2 blocks; median (min-max), n = runs per cell.",
             "throughput = CPU share x ops per CPU second; CPU share = (usr+sys)/real (1.0 = one full CPU).", ""]
    elif which == "x86":
        L = ["# x86 (E1) stress-ng throughput breakdown (descriptive, not gated)", "",
             "Script: `analysis/stress_breakdown.py --set x86` (2026-11-30, after the E1 result; exploratory).",
             "Per-run values from the 30 VALID runs in data/derived/x86-runs.csv; median (min-max), n = runs per cell.",
             "throughput = CPU share x ops per CPU second; CPU share = (usr+sys)/real (1.0 = one full CPU).", ""]
    else:
        L = ["# stress-ng throughput breakdown (exploratory, not gated)", "",
             "Script: `analysis/stress_breakdown.py` (written 2026-11-19, after the RQ2 iomix difference was found).",
             "Per-run values from VALID campaign runs; median (min-max), n = runs per cell.",
             "throughput = CPU share x ops per CPU second; CPU share = (usr+sys)/real (1.0 = one full CPU).", ""]
    for st in ("iomix", "cpu", "vm"):
        L += [f"## {st}", "",
              "| condition | phase | kernel | n | bogo-ops/s (real) | CPU share | ops per CPU s | sys fraction |",
              "|---|---|---|---|---|---|---|---|"]
        for cond in conds:
            for ph in (1, 2):
                for k in kernels:
                    sel = [r for r in rows if r["stressor"] == st and r["condition"] == cond
                           and r["phase"] == ph and r["kernel"] == k]
                    if not sel:
                        continue
                    L.append(f"| {cond} | {ph} | {k} | {len(sel)} | {cell([r['ops_per_real_s'] for r in sel], '.1f')} | "
                             f"{cell([r['cpu_share'] for r in sel], '.3f')} | {cell([r['ops_per_cpu_s'] for r in sel], '.0f')} | "
                             f"{cell([r['sys_frac'] for r in sel], '.3f')} |")
        L.append("")
    out_md = REPO / f"data/derived/{prefix}stress-breakdown.md"
    out_md.write_text("\n".join(L) + "\n", encoding="utf-8")
    print("\n".join(L))
    print(f"-> {out_csv}\n-> {out_md}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
