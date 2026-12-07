"""x86 replication comparison, following paper/x86-rule.md (AGREED 2026-11-22; deviation X1).
Written before any counted x86 run exists.

    python analysis/x86_compare.py <runs_dir> [<name>]
    -> data/derived/<name>-compare.md and <name>-runs.csv   (name default: x86)

<runs_dir> holds the sequencer's run directories x86-<model>-rNN-pP-<UTC>/ (attempt 2 only; attempt 1
is archived separately and never counted). Per the rule:
- A round counts only if each of the three kernels has exactly one VALID run in it (the sequencer
  repeats an INVALID run in place, so INVALID runs are reported, not used).
- Primary: cyclictest p99.99 (all CPUs pooled) and ROS 2 wake latency p99.9. Per kernel pair, the
  paired difference within counted rounds; real only if the seeded bootstrap 95 % CI of the median
  paired difference (10,000 resamples, baseline.BOOT_SEED) excludes 0 AND |median| >= 10 % of this
  platform's median PREEMPT_RT value for that metric.
- Secondary: stress-ng bogo-ops/s per phase (10 % of the RT median) and mean RAPL package power per
  phase (3 % of the median over all counted runs, as paper/energy-rule.md). psys is not used
  (amendment 2).
- Generality check: each pair's primary outcome next to the Pi's cooled outcome from
  data/derived/compare-summary.md (descriptive; never pooled).
"""
from __future__ import annotations

import csv
import random
import re
import statistics
import sys
from itertools import combinations
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import baseline  # noqa: E402
import rtstats  # noqa: E402

REPO = Path(__file__).resolve().parent.parent
KERNELS = ("voluntary", "preempt", "rt")
RUN_RE = re.compile(r"^x86-(voluntary|preempt|rt)-r(\d+)-p(\d+)-")
PRIMARY = (("ct_p99.99_us", "cyclictest p99.99 (us)"), ("ros_wake_us_p99.9", "ROS 2 wake p99.9 (us)"))
LAT_FRAC = 0.10       # of this platform's PREEMPT_RT median (primary and throughput)
POWER_FRAC = 0.03     # of the median over all counted runs (RAPL package power)
PI_SUMMARY = REPO / "data" / "derived" / "compare-summary.md"


def num(v: object) -> float | None:
    try:
        x = float(v)  # type: ignore[arg-type]
    except (TypeError, ValueError):
        return None
    return x if x == x else None


def rapl_phase_w(run: Path, env: dict[str, str]) -> dict[str, float | None]:
    """Mean RAPL package power (W) per phase from the watchdog's energy counter (microjoules)."""
    out: dict[str, float | None] = {"rapl_pkg_w_p1": None, "rapl_pkg_w_p2": None}
    rows = [r for r in csv.DictReader((run / "watchdog.csv").open()) if r.get("rapl_pkg_uj")]
    wrap = num(env.get("rapl_pkg_max_uj")) or 0
    for ph in ("1", "2"):
        a, b = int(env[f"phase{ph}_start_wall_ns"]), int(env[f"phase{ph}_end_wall_ns"])
        s = [(int(r["t_wall_ns"]), int(r["rapl_pkg_uj"])) for r in rows if a <= int(r["t_wall_ns"]) <= b]
        if len(s) < 2:
            continue
        e = 0
        for (_, x0), (_, x1) in zip(s, s[1:]):
            e += x1 - x0 if x1 >= x0 else x1 + wrap - x0     # one wrap at most per 0.5 s sample
        out[f"rapl_pkg_w_p{ph}"] = (e / 1e6) / ((s[-1][0] - s[0][0]) / 1e9)
    return out


def run_metrics(run: Path) -> dict[str, object]:
    """Per-run record: identity, status, primary and secondary metrics."""
    m = RUN_RE.match(run.name)
    rec: dict[str, object] = {"run_id": run.name, "model": m[1] if m else "", "round": int(m[2]) if m else -1,
                              "position": int(m[3]) if m else -1,
                              "status": (run / "STATUS").read_text().strip() if (run / "STATUS").exists() else "MISSING"}
    if not str(rec["status"]).startswith("VALID"):
        return rec
    env = rtstats.read_env(run / "manifest.env")
    params = rtstats.read_params(run / "params-x86.env")
    rec.update({k: env.get(k) for k in ("kernel", "harness_sha256", "params_sha256", "no_turbo_during_run",
                                        "thp_enabled", "i915_loaded", "start_temp_mC", "throttle_total_before",
                                        "throttle_total_after", "logged_in_users_at_start")})
    rec.update(rtstats.cyclictest_summary(rtstats.parse_cyclictest_hist(run / "cyclictest-hist.txt")))
    rec.update(rtstats.ros2_summary(run / "ros2-loop.csv", run / "ros2-sink.csv", int(params.get("LOOP_PERIOD_US", "1000"))))
    for ph in ("1", "2"):
        rec.update(rtstats.stress_summary(run / f"stress-phase{ph}.txt", ph))
    rec.update(rapl_phase_w(run, env))
    return {k: v for k, v in rec.items() if not isinstance(v, (list, dict))}


def counted_rounds(recs: list[dict[str, object]], L: list[str]) -> dict[int, dict[str, dict[str, object]]]:
    by: dict[int, dict[str, list[dict[str, object]]]] = {}
    for r in recs:
        if str(r["status"]).startswith("VALID") and r["model"] in KERNELS:
            by.setdefault(int(r["round"]), {}).setdefault(str(r["model"]), []).append(r)
    rounds: dict[int, dict[str, dict[str, object]]] = {}
    for rnd in sorted(by):
        ks = by[rnd]
        if all(len(ks.get(k, [])) == 1 for k in KERNELS):
            rounds[rnd] = {k: ks[k][0] for k in KERNELS}
        else:
            L.append(f"- round {rnd}: not counted (VALID runs per kernel: "
                     + ", ".join(f"{k} {len(ks.get(k, []))}" for k in KERNELS) + ")")
    return rounds


def compare(metric: str, label: str, rounds: dict[int, dict[str, dict[str, object]]], L: list[str],
            threshold: float, lower_better: bool) -> dict[tuple[str, str], str]:
    """Paired comparison per kernel pair; returns pair -> winner kernel / 'none' (or 'n/a')."""
    out: dict[tuple[str, str], str] = {}
    L += ["", f"### {label}", "", f"Smallest difference of interest: {threshold:.4g}.", "",
          "| kernel | n | median | min | max |", "|---|---|---|---|---|"]
    for k in KERNELS:
        ks = sorted(x for x in (num(rr[k].get(metric)) for rr in rounds.values()) if x is not None)
        L.append(f"| {k} | {len(ks)} | " + (f"{statistics.median(ks):.5g} | {ks[0]:.5g} | {ks[-1]:.5g} |" if ks else "n/a | | |"))
    L += ["", "| pair (A - B) | rounds | median paired diff | 95 % CI | verdict |", "|---|---|---|---|---|"]
    for a, b in combinations(KERNELS, 2):
        diffs = [num(rr[a].get(metric)) for rr in rounds.values()]
        diffs = sorted(x - y for x, y in zip(diffs, (num(rr[b].get(metric)) for rr in rounds.values()))
                       if x is not None and y is not None)
        if len(diffs) < 3:
            L.append(f"| {a} - {b} | {len(diffs)} | n/a | n/a | too few rounds |"); out[(a, b)] = "n/a"; continue
        med = statistics.median(diffs)
        lo, hi = baseline.boot_median_ci(diffs, random.Random(baseline.BOOT_SEED))
        real = (lo > 0 or hi < 0) and abs(med) >= threshold
        if not real:
            verdict, win = "no detectable difference", "none"
        elif lower_better:
            win = b if med > 0 else a
            verdict = f"{win} better"
        else:
            win = a if med > 0 else b
            verdict = f"real difference ({win} higher)"
        out[(a, b)] = win
        L.append(f"| {a} - {b} | {len(diffs)} | {med:.4g} | [{lo:.4g}, {hi:.4g}] | {verdict} |")
    return out


def pi_cooled_outcomes(path: Path = PI_SUMMARY) -> dict[tuple[str, str, str], str]:
    """(kernelA, kernelB, metric label) -> winner kernel or 'none', from the Pi's RQ1 cooled rows."""
    out: dict[tuple[str, str, str], str] = {}
    if not path.exists():
        return out
    for line in path.read_text(encoding="utf-8").splitlines():
        c = [x.strip() for x in line.strip().strip("|").split("|")]
        if len(c) == 8 and c[0].endswith("-cooled") and c[1].endswith("-cooled"):
            a, b = c[0][:-7], c[1][:-7]
            m = re.search(r"\((\w+)-cooled\)", c[7])
            out[(a, b, c[2])] = m[1] if (m and "better" in c[7]) else "none"
    return out


def main(argv: list[str]) -> int:
    runs_dir = Path(argv[1]); name = argv[2] if len(argv) > 2 else "x86"
    recs = [run_metrics(d) for d in sorted(p for p in runs_dir.iterdir() if p.is_dir() and RUN_RE.match(p.name))]
    L = [f"# x86 comparison: {name}", "", "Rule: `paper/x86-rule.md` (AGREED 2026-11-22, deviation X1). "
         "Script: `analysis/x86_compare.py` (written before any counted run).", "",
         f"Runs found: {len(recs)}; VALID: {sum(str(r['status']).startswith('VALID') for r in recs)}.", ""]
    for r in recs:
        if not str(r["status"]).startswith("VALID"):
            L.append(f"- {r['run_id']}: {r['status']} (not used)")
    rounds = counted_rounds(recs, L)
    L += ["", f"Counted rounds: {len(rounds)} ({', '.join(map(str, rounds))}); target 10.", ""]
    hashes = sorted({str(rr[k].get("harness_sha256")) for rr in rounds.values() for k in KERNELS})
    L.append(f"harness_sha256 in counted runs: {', '.join(h[:8] for h in hashes) or 'none'}")
    nt = sorted({str(rr[k].get("no_turbo_during_run")) for rr in rounds.values() for k in KERNELS})
    L.append(f"no_turbo_during_run in counted runs: {', '.join(nt) or 'none'}")
    outcomes: dict[str, dict[tuple[str, str], str]] = {}
    L += ["", "## Primary (rule: CI excludes 0 and |median| >= 10 % of the x86 PREEMPT_RT median)"]
    for metric, label in PRIMARY:
        rt = [x for x in (num(rr["rt"].get(metric)) for rr in rounds.values()) if x is not None]
        thr = LAT_FRAC * statistics.median(rt) if rt else float("inf")
        outcomes[label] = compare(metric, label, rounds, L, thr, lower_better=True)
    L += ["", "## Secondary"]
    for ph in ("1", "2"):
        for st in ("cpu", "vm", "iomix"):
            metric = f"bogo_s_{st}_{ph}"
            rt = [x for x in (num(rr["rt"].get(metric)) for rr in rounds.values()) if x is not None]
            thr = LAT_FRAC * statistics.median(rt) if rt else float("inf")
            compare(metric, f"stress-ng {st} bogo-ops/s, phase {ph} (10 % of RT median)", rounds, L, thr, lower_better=False)
        metric = f"rapl_pkg_w_p{ph}"
        allv = [x for x in (num(rr[k].get(metric)) for rr in rounds.values() for k in KERNELS) if x is not None]
        thr = POWER_FRAC * statistics.median(allv) if allv else float("inf")
        compare(metric, f"RAPL package power, phase {ph}, W (3 % of the median)", rounds, L, thr, lower_better=False)
    pi = pi_cooled_outcomes()
    L += ["", "## Generality check (descriptive): x86 outcome next to the Pi's cooled outcome", "",
          "| pair | metric | x86 better | Pi cooled better | same |", "|---|---|---|---|---|"]
    for _, label in PRIMARY:
        for (a, b), win in outcomes[label].items():
            p = pi.get((a, b, label), "?")
            L.append(f"| {a} vs {b} | {label} | {win} | {p} | {'yes' if win == p else 'no' if p != '?' and win != 'n/a' else 'n/a'} |")
    out_dir = REPO / "data" / "derived"
    md = out_dir / f"{name}-compare.md"
    md.write_text("\n".join(L) + "\n", encoding="utf-8")
    cols: list[str] = []
    for r in recs:
        cols += [k for k in r if k not in cols]
    with (out_dir / f"{name}-runs.csv").open("w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=cols); w.writeheader(); w.writerows(recs)
    print("\n".join(L)); print(f"-> {md}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv))
