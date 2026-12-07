"""Descriptive per-kernel figures for the energy-4 block (D4), for the paper text.

Reads data/derived/energy-4-energy-runs.csv (written by analysis/energy.py block --source pmic) and
writes data/derived/energy-4-descriptives.md. Not gated; the comparison is in
energy-4-energy-summary.md.
Usage: python analysis/energy4_descriptives.py
"""
import csv
import statistics
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
SRC = REPO / "data" / "derived" / "energy-4-energy-runs.csv"
OUT = REPO / "data" / "derived" / "energy-4-descriptives.md"
KERNELS = ("voluntary", "preempt", "rt")


def rng(xs, fmt):
    return f"{min(xs):{fmt}}-{max(xs):{fmt}}"


def main() -> int:
    rows = [r for r in csv.DictReader(SRC.open()) if r["counted"] in ("True", "1", "true")]
    L = ["# energy-4 descriptives (D4, PMIC rail power)", "",
         f"Source: `{SRC.relative_to(REPO).as_posix()}` (counted runs only). Script: `analysis/energy4_descriptives.py`.", "",
         f"Counted runs: {len(rows)}. Status: {sorted({r['status'] for r in rows})}. "
         f"throttled_before: {sorted({r['throttled_before'] for r in rows})}; "
         f"throttled_after: {sorted({r['throttled_after'] for r in rows})}; "
         f"under-voltage-now samples: {sum(int(r['uv_now_samples'] or 0) for r in rows)}.",
         f"PMIC coverage min {min(float(r['pmic_coverage']) for r in rows):.3f}; "
         f"rail step max {100 * max(float(r['pmic_step_frac']) for r in rows):.3f} %; "
         f"EXT5V min over measured windows {min(float(r['ext5v_V_min']) for r in rows):.3f} V; "
         f"SoC temp max {max(float(r['temp_max_C']) for r in rows):.2f} C.", "",
         "| kernel | n | rail W mean (median, range) | phase 1 W (median) | phase 2 W (median) | "
         "cpu bogo-ops/s p1 (median) | J per cpu bogo-op p1 (median) | PMIC samples per run (range) | temp max C (range) |",
         "|---|---|---|---|---|---|---|---|---|"]
    for k in KERNELS:
        g = [r for r in rows if r["model"] == k]
        f = lambda c: [float(r[c]) for r in g]  # noqa: E731
        L.append(f"| {k} | {len(g)} | {statistics.median(f('pmic_W_mean')):.3f} ({rng(f('pmic_W_mean'), '.3f')}) | "
                 f"{statistics.median(f('pmic_W_p1')):.3f} | {statistics.median(f('pmic_W_p2')):.3f} | "
                 f"{statistics.median(f('bogo_s_cpu_p1')):.1f} | {statistics.median(f('J_per_cpu_bogo_op_p1')):.5f} | "
                 f"{rng([int(r['pmic_samples']) for r in g], 'd')} | {rng(f('temp_max_C'), '.2f')} |")
    OUT.write_text("\n".join(L) + "\n", encoding="utf-8")
    print("\n".join(L))
    print(f"-> {OUT}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
