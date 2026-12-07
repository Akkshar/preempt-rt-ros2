#!/usr/bin/env python3
"""Energy analysis (RQ2, deviation D2) following paper/energy-rule.md (AGREED 2026-10-29).
Standard library only. Written 2026-11-16, BEFORE any energy pilot or energy-block data existed.

    python3 analysis/energy.py pilot pilot-energy-1
    python3 analysis/energy.py block energy-1-r01-voluntary energy-1-r01-preempt ...   # or: block --glob 'energy-1-r*'

Per-run figures come from rtstats.watchdog_summary via derive.summarise_run (sys_power_W_mean,
sys_power_W_p1/p2, pack_power_share), so the pilot and the block use the same code as runs.csv.
Only VALID runs whose watchdog log carries vbus_mA (harness with D2) are used.

PILOT (energy-rule.md "Pilot gate"); all three must pass, else RQ2 = throughput only:
 1. Resolution. For each run, over the measured window (phase 1 start to phase 2 end), the
    smallest positive gap between distinct vbus_mA readings is an upper bound on the gauge's
    current step. Pass if that gap is <= 1 % of the run's median vbus_mA, in every run.
 2. Pack share. "pack_power_share has a median below 5 % per run" is read as: per run, the median
    over samples of |pack power| / system power < 5 %, in every run. The rtstats field
    pack_power_share (ratio of means) is printed beside it; if the two disagree about the 5 % line
    the gate is reported as UNDECIDED and the user decides (interpretation fixed here, before data).
 3. Noise. Coefficient of variation (sample stdev / mean, as baseline.py) of sys_power_W_mean
    across the pilot's VALID runs < 1.5 % (half the 3 % smallest difference of interest).
    Needs >= 3 VALID runs, all on one kernel.
 4. Supply (ADDED 2026-11-17, deviation D3, AFTER pilot-energy-1 and energy-1 session 1 data were
    seen; energy-rule.md "Amendment D3"). Over EVERY run directory of the pilot, VALID or not: no
    under-voltage bit (0x1 now, 0x10000 has-occurred) in throttled_before or throttled_after, and no
    watchdog sample with the under-voltage-now bit. One event anywhere fails the gate.

D4 (AGREED 2026-11-19, written before any D4 data; energy-rule.md "Deviation D4"): with --source pmic the
power is the Pi 5 PMIC's rail power from pmic.csv (sum of NAME_A x NAME_V over every channel pair,
time-weighted mean over the measured window). Gate 1 = the summed per-rail current step (smallest
gap between distinct readings x median voltage) <= 1 % of the median rail power; gate 2 = PMIC
readings for >= 95 % of watchdog samples in every VALID run; gate 3 = CV of pmic_W_mean < 1.5 %;
gate 4 unchanged. Block comparison unchanged, on pmic_W_mean (secondary: pmic_W_p1 / bogo_s_cpu_p1).
Outputs carry the block name as before; run pilot/block with --source pmic.

D3 also applies to the counted runs (pilot and block): a run is usable only if throttled_before is
0x0, because run.sh ignores sticky bits already set at the start, which hides new events.

BLOCK (energy-rule.md "Design" and "Comparison"):
 - Block names energy-<n>-rNN-<kernel>; one run per block; round = rNN.
 - A round counts only if it has exactly one VALID D2 run per kernel and its room state is known
   and unchanged. Room state comes from data/raw/<prefix>-sessions/room-log.csv (columns: session,
   first_round, last_round, fan, ac, window, changed_rounds, note; changed_rounds = space-separated
   round numbers during which the room changed). A round covered by several session rows (a
   session stopped mid-round) counts only if their fan/ac/window agree. Rounds not covered by a row are excluded
   ("room state not noted"). Every exclusion is listed with its reason.
 - Smallest difference of interest (SDI) = 3 % of the median sys_power_W_mean over all runs of the
   counted rounds. For each kernel pair, paired differences A - B within each counted round;
   real if the seeded bootstrap 95 % CI of the median paired difference (10,000 resamples,
   baseline.BOOT_SEED) excludes 0 AND |median paired difference| >= SDI. Else "no detectable
   difference", interval shown.
 - Secondary: energy per unit work, J per cpu bogo-op = sys_power_W_p1 / bogo_s_cpu_p1, same rule
   with its own SDI (3 % of its median over counted runs).

Writes data/derived/<name>-energy-runs.csv and <name>-energy-summary.md.
"""
from __future__ import annotations

import argparse
import csv
import fnmatch
import random
import re
import statistics
import sys
from itertools import combinations
from pathlib import Path

import derive
import rtstats
from baseline import BOOT_SEED, boot_median_ci, number

REPO = Path(__file__).resolve().parent.parent
RAW = REPO / "data" / "raw"
DERIVED = REPO / "data" / "derived"
KERNELS = ["voluntary", "preempt", "rt"]
KERNEL_OF = {"6.12.105-voluntary-v2+": "voluntary", "6.12.105-preempt-v2+": "preempt",
             "6.12.105-rt-v2+": "rt"}
RESOLUTION_MAX = 0.01
PACK_SHARE_MAX = 0.05
SDI_FRACTION = 0.03
CV_MAX = SDI_FRACTION / 2
UV_BITS = 0x10001             # get_throttled: under-voltage now (bit 0) / has occurred (bit 16)
# Power source: "hat" = D2 (HAT gauge, VBUS minus pack), "pmic" = D4 (PMIC rail power, pmic.csv).
SOURCE = "hat"
METRIC = {"hat": {"mean": "sys_power_W_mean", "p1": "sys_power_W_p1"},
          "pmic": {"mean": "pmic_W_mean", "p1": "pmic_W_p1"}}
PMIC_COVERAGE_MIN = 0.95      # D4: PMIC readings for at least 95 % of watchdog samples in the window
BLOCK_RE = re.compile(r"^(?P<prefix>energy-\d+)-r(?P<round>\d+)-(?P<kernel>voluntary|preempt|rt)$")


def run_dirs(blocks: list[str]) -> list[Path]:
    out = []
    for b in blocks:
        bd = RAW / b
        if not bd.is_dir():
            raise SystemExit(f"no such block: {bd}")
        out += sorted(p for p in bd.iterdir() if p.is_dir())
    return out


def measured_rows(d: Path) -> tuple[list[dict[str, str]], dict[str, str]]:
    env = rtstats.read_env(d / "manifest.env")
    p1, end = int(env["phase1_start_wall_ns"]), int(env["phase2_end_wall_ns"])
    rows = [r for r in csv.DictReader((d / "watchdog.csv").open())
            if r["temp_mC"] and p1 <= int(r["t_wall_ns"]) <= end]
    return rows, env


def gauge_rows(rows: list[dict[str, str]]) -> list[dict[str, str]]:
    return [r for r in rows if r.get("vbus_mA") and r["bat_mA"] and r["vbus_mV"]
            and r["bat_mV"] not in ("", "0")]


def run_record(d: Path) -> dict[str, object]:
    s = derive.summarise_run(d)
    rec: dict[str, object] = {k: s.get(k) for k in (
        "block", "run_id", "status", "kernel", "sys_power_W_mean", "sys_power_W_p1", "sys_power_W_p2",
        "pack_power_share", "sys_energy_J", "bogo_s_cpu_p1", "temp_max_C", "fan_rpm_median",
        "throttled_flags_seen")}
    rec["model"] = KERNEL_OF.get(str(s.get("kernel")), "")
    env = rtstats.read_env(d / "manifest.env") if (d / "manifest.env").exists() else {}
    rec["harness_sha256"] = env.get("harness_sha256", "")
    rec["throttled_before"] = env.get("throttled_before", "")
    rec["throttled_after"] = env.get("throttled_after", "")
    rec["uv_now_samples"] = None
    if (d / "watchdog.csv").exists():
        rec["uv_now_samples"] = sum(1 for r in csv.DictReader((d / "watchdog.csv").open())
                                    if r.get("throttled") and hexint(r["throttled"]) & 0x1)
    rec["d2"] = False
    if (d / "watchdog.csv").exists() and "phase2_end_wall_ns" in env:
        g = gauge_rows(measured_rows(d)[0])
        rec["d2"] = bool(g)
        if g:
            ma = sorted({int(r["vbus_mA"]) for r in g})
            gaps = [b - a for a, b in zip(ma, ma[1:]) if b > a]
            med = statistics.median(int(r["vbus_mA"]) for r in g)
            rec["gauge_samples"] = len(g)
            rec["vbus_mA_median"] = med
            rec["vbus_mA_distinct"] = len(ma)
            rec["vbus_mA_min_gap"] = min(gaps) if gaps else None
            rec["vbus_step_frac"] = (min(gaps) / med) if gaps and med else None
            shares = []
            for r in g:
                pack = int(r["bat_mV"]) * int(r["bat_mA"])
                sysw = int(r["vbus_mV"]) * int(r["vbus_mA"]) - pack
                if sysw > 0:
                    shares.append(abs(pack) / sysw)
            rec["pack_share_sample_median"] = statistics.median(shares) if shares else None
            rec["vbus_mV_median"] = statistics.median(int(r["vbus_mV"]) for r in g)
            rec["bat_mV_median"] = statistics.median(int(r["bat_mV"]) for r in g)
    if (d / "pmic.csv").exists() and "phase2_end_wall_ns" in env:
        rec.update(pmic_record(d, env))
    sp, bo = number(rec[METRIC[SOURCE]["p1"]] if METRIC[SOURCE]["p1"] in rec else None), number(rec["bogo_s_cpu_p1"])
    rec["J_per_cpu_bogo_op_p1"] = sp / bo if sp is not None and bo else None
    return rec


# --- D4: PMIC rail power (2026-11-19, written before any D4 data) ------------------------------
# Rail power = sum over every PMIC channel pair NAME_A / NAME_V of current x voltage, per sample.
# Channels without a pair (e.g. EXT5V_V, the 5 V input voltage) are not summed. Means are
# time-weighted (trapezoid) over the measured window, as rtstats does for the HAT power.

def pmic_power(row: dict[str, str]) -> tuple[float | None, list[str]]:
    rails = sorted(k[:-2] for k in row if k.endswith("_A") and f"{k[:-2]}_V" in row)
    try:
        return sum(float(row[f"{n}_A"]) * float(row[f"{n}_V"]) for n in rails), rails
    except (ValueError, KeyError):
        return None, rails


def trapezoid_mean(ts: list[int], vs: list[float]) -> float | None:
    if len(ts) < 2 or ts[-1] <= ts[0]:
        return None
    area = sum((vs[i] + vs[i + 1]) / 2 * (ts[i + 1] - ts[i]) for i in range(len(ts) - 1))
    return area / (ts[-1] - ts[0])


def pmic_record(d: Path, env: dict[str, str]) -> dict[str, object]:
    p1s, p1e = int(env["phase1_start_wall_ns"]), int(env["phase1_end_wall_ns"])
    p2s, p2e = int(env["phase2_start_wall_ns"]), int(env["phase2_end_wall_ns"])
    rows = list(csv.DictReader((d / "pmic.csv").open()))
    samples, rails = [], []
    for r in rows:
        t = int(r["t_wall_ns"])
        if p1s <= t <= p2e:
            w, rails = pmic_power(r)
            if w is not None:
                samples.append((t, w, r))
    out: dict[str, object] = {"pmic_samples": len(samples), "pmic_rails": " ".join(rails)}
    wd = measured_rows(d)[0] if (d / "watchdog.csv").exists() else []
    out["pmic_coverage"] = len(samples) / len(wd) if wd else None
    if len(samples) < 2:
        return out

    def window(a: int, b: int) -> float | None:
        s = [(t, w) for t, w, _ in samples if a <= t <= b]
        return trapezoid_mean([t for t, _ in s], [w for _, w in s])
    out["pmic_W_mean"] = trapezoid_mean([t for t, _, _ in samples], [w for _, w, _ in samples])
    out["pmic_W_p1"], out["pmic_W_p2"] = window(p1s, p1e), window(p2s, p2e)
    # Resolution: per rail, the smallest positive gap between distinct current readings times
    # that rail's median voltage = an upper bound on its power step; summed over rails, as a
    # fraction of the median rail power (gate 1 under D4).
    step = 0.0
    for n in rails:
        cur = sorted({float(r[f"{n}_A"]) for _, _, r in samples})
        gaps = [b - a for a, b in zip(cur, cur[1:]) if b > a]
        if gaps:
            step += min(gaps) * statistics.median(float(r[f"{n}_V"]) for _, _, r in samples)
    med = statistics.median(w for _, w, _ in samples)
    out["pmic_W_median"] = med
    out["pmic_step_frac"] = step / med if med else None
    out["ext5v_V_min"] = min((float(r["EXT5V_V"]) for _, _, r in samples if r.get("EXT5V_V")), default=None)
    return out


def hexint(s: object) -> int:
    """get_throttled value; unreadable or missing counts as 'flags set' (fails safe)."""
    try:
        return int(str(s), 16)
    except ValueError:
        return 0xFFFFFFFF


def clear_start(r: dict[str, object]) -> bool:
    return hexint(r["throttled_before"]) == 0


def usable(r: dict[str, object]) -> bool:
    if r["status"] != "VALID" or not clear_start(r):
        return False
    if SOURCE == "pmic":
        cov = number(r.get("pmic_coverage"))
        return number(r.get("pmic_W_mean")) is not None and cov is not None and cov >= PMIC_COVERAGE_MIN
    return bool(r["d2"]) and number(r["sys_power_W_mean"]) is not None


def uv_events(r: dict[str, object]) -> list[str]:
    """Under-voltage evidence in one run (gate 4)."""
    out = []
    for k in ("throttled_before", "throttled_after"):
        if hexint(r[k]) & UV_BITS:
            out.append(f"{k}={r[k] or 'missing'}")
    if r["uv_now_samples"] is None:
        out.append("no watchdog log")
    elif r["uv_now_samples"]:
        out.append(f"{r['uv_now_samples']} UV-now samples")
    return out


def write_runs(name: str, recs: list[dict[str, object]]) -> Path:
    DERIVED.mkdir(parents=True, exist_ok=True)
    cols: list[str] = []
    for r in recs:
        cols += [k for k in r if k not in cols]
    out = DERIVED / f"{name}-energy-runs.csv"
    with out.open("w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=cols)
        w.writeheader()
        w.writerows(recs)
    return out


def f(v: object, spec: str = ".4g") -> str:
    x = number(v)
    return "n/a" if x is None else format(x, spec)


def pct(v: object) -> str:
    x = number(v)
    return "n/a" if x is None else f"{100 * x:.3g} %"


# --- pilot ------------------------------------------------------------------------------

def pilot(blocks: list[str]) -> int:
    name = blocks[0] if len(blocks) == 1 else "pilot-pooled"
    recs = [run_record(d) for d in run_dirs(blocks)]
    use = [r for r in recs if usable(r)]
    L = [f"# Energy pilot gates: {', '.join(blocks)}", "",
         "Rule: paper/energy-rule.md (AGREED 2026-10-29; gate 4 and the clear-start condition added "
         "2026-11-17 as deviation D3). Script: analysis/energy.py.", "",
         f"Runs: {len(recs)}; usable (VALID, D2 telemetry, throttled_before 0x0): {len(use)}.", "",
         "| run | status | kernel | thr before | thr after | UV samples | sys W mean | p1 W | p2 W | VBUS mA median | min mA gap | step % | pack share (sample median) | pack_power_share (ratio of means) | max C |",
         "|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|"]
    for r in recs:
        L.append(f"| {r['run_id']} | {r['status']} | {r['model']} | {r['throttled_before']} | "
                 f"{r['throttled_after']} | {r['uv_now_samples']} | {f(r['sys_power_W_mean'])} | "
                 f"{f(r['sys_power_W_p1'])} | {f(r['sys_power_W_p2'])} | {f(r.get('vbus_mA_median'))} | "
                 f"{f(r.get('vbus_mA_min_gap'))} | {pct(r.get('vbus_step_frac'))} | "
                 f"{pct(r.get('pack_share_sample_median'))} | {pct(r['pack_power_share'])} | {f(r['temp_max_C'])} |")
    # gate 1
    steps = [number(r.get("vbus_step_frac")) for r in use]
    if use and all(s is not None for s in steps):
        g1 = "PASS" if all(s <= RESOLUTION_MAX for s in steps) else "FAIL"
        d1 = f"largest per-run step {100 * max(steps):.3g} % of reading (limit 1 %)"
    else:
        g1, d1 = "FAIL", "no usable VBUS current readings"
    # gate 2
    a = [number(r.get("pack_share_sample_median")) for r in use]
    b = [number(r["pack_power_share"]) for r in use]
    if use and all(x is not None for x in a + b):
        pa, pb = all(x < PACK_SHARE_MAX for x in a), all(x < PACK_SHARE_MAX for x in b)
        g2 = "PASS" if pa and pb else "FAIL" if not pa and not pb else "UNDECIDED"
        d2 = (f"per-run sample median max {100 * max(a):.3g} %; pack_power_share max {100 * max(b):.3g} % "
              f"(limit 5 %)")
    else:
        g2, d2 = "FAIL", "pack share not computable"
    # gate 3
    kernels = {r["model"] for r in use}
    xs = [number(r["sys_power_W_mean"]) for r in use]
    # (2026-11-19 bug fix: under --source pmic with the gauge absent these are None; the PMIC
    # branch below replaces gate 3 anyway, so only skip the computation -- no gate changes.)
    if len(use) >= 3 and len(kernels) == 1 and all(x is not None for x in xs):
        cv = statistics.stdev(xs) / statistics.fmean(xs)
        g3 = "PASS" if cv < CV_MAX else "FAIL"
        d3 = f"CV of sys_power_W_mean = {100 * cv:.3g} % over {len(xs)} runs (limit {100 * CV_MAX:.3g} %)"
    else:
        g3, d3 = "FAIL", f"needs >= 3 VALID D2 runs on one kernel (have {len(use)}, kernels {sorted(kernels)})"
    g2_name = "2 pack share"
    if SOURCE == "pmic":
        # D4 (2026-11-19): gates 1-3 on PMIC rail power; gate 2 becomes data coverage (no pack term).
        L += ["", "PMIC rail power per run (D4):", "",
              "| run | rail W mean | p1 W | p2 W | samples | coverage | step % | rails | EXT5V min V |",
              "|---|---|---|---|---|---|---|---|---|"]
        for r in recs:
            L.append(f"| {r['run_id']} | {f(r.get('pmic_W_mean'))} | {f(r.get('pmic_W_p1'))} | {f(r.get('pmic_W_p2'))} | "
                     f"{r.get('pmic_samples', 'n/a')} | {pct(r.get('pmic_coverage'))} | {pct(r.get('pmic_step_frac'))} | "
                     f"{r.get('pmic_rails', '')} | {f(r.get('ext5v_V_min'))} |")
        steps = [number(r.get("pmic_step_frac")) for r in use]
        if use and all(s is not None for s in steps):
            g1 = "PASS" if all(s <= RESOLUTION_MAX for s in steps) else "FAIL"
            d1 = f"largest per-run summed rail step {100 * max(steps):.3g} % of the median (limit 1 %)"
        else:
            g1, d1 = "FAIL", "no usable PMIC readings"
        covs = [number(r.get("pmic_coverage")) for r in recs if r["status"] == "VALID"]
        g2_name = "2 coverage (D4)"
        if covs and all(c is not None for c in covs):
            g2 = "PASS" if all(c >= PMIC_COVERAGE_MIN for c in covs) else "FAIL"
            d2 = f"lowest PMIC coverage {100 * min(covs):.3g} % of watchdog samples (limit {100 * PMIC_COVERAGE_MIN:.0f} %)"
        else:
            g2, d2 = "FAIL", "PMIC coverage not computable"
        xs = [number(r.get("pmic_W_mean")) for r in use]
        if len(use) >= 3 and len(kernels) == 1:
            cv = statistics.stdev(xs) / statistics.fmean(xs)
            g3 = "PASS" if cv < CV_MAX else "FAIL"
            d3 = f"CV of pmic_W_mean = {100 * cv:.3g} % over {len(xs)} runs (limit {100 * CV_MAX:.3g} %)"
        else:
            g3, d3 = "FAIL", f"needs >= 3 usable runs on one kernel (have {len(use)}, kernels {sorted(kernels)})"
    # gate 4 (D3, added 2026-11-17): every run directory, VALID or not
    bad = [(r["run_id"], uv_events(r)) for r in recs]
    bad = [(k, e) for k, e in bad if e]
    if not recs:
        g4, d4 = "FAIL", "no runs"
    elif bad:
        g4, d4 = "FAIL", "under-voltage in " + "; ".join(f"{k}: {', '.join(e)}" for k, e in bad)
    else:
        g4, d4 = "PASS", f"no under-voltage flag or sample in any of {len(recs)} runs"
    verdicts = [("1 resolution", g1, d1), (g2_name, g2, d2), ("3 noise", g3, d3), ("4 supply (D3)", g4, d4)]
    L += ["", "| gate | result | detail |", "|---|---|---|"] + [f"| {g} | {v} | {d} |" for g, v, d in verdicts]
    overall = "PASS" if all(v == "PASS" for _, v, _ in verdicts) else \
        "UNDECIDED (user decision)" if all(v in ("PASS", "UNDECIDED") for _, v, _ in verdicts) else "FAIL"
    L += ["", f"**Overall: {overall}.** If FAIL, RQ2 is reported as throughput only and energy as future work."]
    runs_csv = write_runs(name, recs)
    md = DERIVED / f"{name}-energy-summary.md"
    md.write_text("\n".join(L) + "\n", encoding="utf-8")
    print("\n".join(L))
    print(f"\n-> {runs_csv}\n-> {md}")
    return 0 if overall == "PASS" else 3


# --- block ------------------------------------------------------------------------------

def read_rooms(prefix: str) -> list[dict[str, str]]:
    p = RAW / f"{prefix}-sessions" / "room-log.csv"
    return list(csv.DictReader(p.open())) if p.exists() else []


def room_exclusion(rnd: int, rooms: list[dict[str, str]]) -> str | None:
    cover = [r for r in rooms if int(r["first_round"]) <= rnd <= int(r["last_round"])]
    if not cover:
        return "room state not noted"
    if any(str(rnd) in r.get("changed_rounds", "").split() for r in cover):
        return "room state changed during the round"
    if len({(r["fan"], r["ac"], r["window"]) for r in cover}) > 1:
        return "round spans sessions with different room states"
    return None


def compare(metric: str, label: str, rounds: dict[int, dict[str, dict[str, object]]], L: list[str]) -> None:
    vals = [number(r[metric]) for rr in rounds.values() for r in rr.values()]
    if not vals or any(v is None for v in vals):
        L.append(f"\n{label}: missing values in counted runs; not compared.")
        return
    sdi = SDI_FRACTION * statistics.median(vals)
    L += ["", f"### {label}", "",
          f"Median over counted runs {statistics.median(vals):.5g}; SDI (3 %) = {sdi:.4g}.", "",
          "| kernel | n | median | min | max |", "|---|---|---|---|---|"]
    for k in KERNELS:
        ks = sorted(number(rr[k][metric]) for rr in rounds.values())
        L.append(f"| {k} | {len(ks)} | {statistics.median(ks):.5g} | {ks[0]:.5g} | {ks[-1]:.5g} |")
    L += ["", "| pair (A - B) | rounds | median paired diff | 95 % CI | % of median | verdict |",
          "|---|---|---|---|---|---|"]
    for a, b in combinations(KERNELS, 2):
        diffs = sorted(number(rr[a][metric]) - number(rr[b][metric]) for rr in rounds.values())
        med = statistics.median(diffs)
        if len(diffs) >= 3:
            lo, hi = boot_median_ci(diffs, random.Random(BOOT_SEED))
            real = (lo > 0 or hi < 0) and abs(med) >= sdi
            ci = f"[{lo:.4g}, {hi:.4g}]"
            verdict = "real difference" if real else "no detectable difference"
        else:
            ci, verdict = "n/a", "too few rounds"
        L.append(f"| {a} - {b} | {len(diffs)} | {med:.4g} | {ci} | {100 * med / statistics.median(vals):.3g} % | {verdict} |")


def block(blocks: list[str]) -> int:
    recs, prefixes = [], set()
    for b in blocks:
        m = BLOCK_RE.match(b)
        if not m:
            raise SystemExit(f"not an energy block name: {b}")
        prefixes.add(m["prefix"])
        for d in run_dirs([b]):
            r = run_record(d)
            r["round"], r["block_kernel"] = int(m["round"]), m["kernel"]
            recs.append(r)
    if len(prefixes) != 1:
        raise SystemExit(f"blocks from more than one energy block: {sorted(prefixes)}")
    prefix = prefixes.pop()
    rooms = read_rooms(prefix)
    by_round: dict[int, list[dict[str, object]]] = {}
    for r in recs:
        by_round.setdefault(int(r["round"]), []).append(r)
    counted: dict[int, dict[str, dict[str, object]]] = {}
    excluded: list[tuple[int, str]] = []
    for rnd in sorted(by_round):
        rs = by_round[rnd]
        ok = [r for r in rs if usable(r)]
        why = None
        if any(r["model"] != r["block_kernel"] for r in rs):
            why = "kernel in manifest differs from block name"
        elif sorted(r["model"] for r in ok) != sorted(KERNELS):
            why = (f"not exactly one VALID D2 run with clear start flags per kernel "
                   f"(usable: {sorted(r['model'] for r in ok)})")
        else:
            why = room_exclusion(rnd, rooms)
        if why:
            excluded.append((rnd, why))
        else:
            counted[rnd] = {r["model"]: r for r in ok}
    for r in recs:
        r["counted"] = int(r["round"]) in counted
    L = [f"# Energy block {prefix}", "",
         "Rule: paper/energy-rule.md (AGREED 2026-10-29; clear-start condition added 2026-11-17 as "
         "deviation D3). Script: analysis/energy.py.", "",
         f"Runs: {len(recs)} in {len(by_round)} rounds; counted rounds: {len(counted)} "
         f"({', '.join(str(k) for k in counted) or 'none'}); target 10.", ""]
    if excluded:
        L += ["Excluded rounds:", ""] + [f"- round {k}: {w}" for k, w in excluded] + [""]
    harness = sorted({str(r["harness_sha256"])[:8] for r in recs})
    L.append(f"harness_sha256 seen: {', '.join(harness)}")
    if counted:
        compare(METRIC[SOURCE]["mean"],
                "Primary: PMIC rail power (D4), mean over measured phases (W)" if SOURCE == "pmic"
                else "Primary: system power, mean over measured phases (W)", counted, L)
        compare("J_per_cpu_bogo_op_p1", "Secondary: energy per unit work, phase 1 (J per cpu bogo-op)", counted, L)
    name = prefix
    runs_csv = write_runs(name, recs)
    md = DERIVED / f"{name}-energy-summary.md"
    md.write_text("\n".join(L) + "\n", encoding="utf-8")
    print("\n".join(L))
    print(f"\n-> {runs_csv}\n-> {md}")
    return 0


def main(argv: list[str]) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("mode", choices=["pilot", "block"])
    ap.add_argument("blocks", nargs="*")
    ap.add_argument("--glob", help="block-name pattern under data/raw (block mode)")
    ap.add_argument("--source", choices=["hat", "pmic"], default="hat",
                    help="power source: hat = D2 (HAT gauge, default), pmic = D4 (PMIC rail power)")
    a = ap.parse_args(argv)
    global SOURCE
    SOURCE = a.source
    blocks = list(a.blocks)
    if a.glob:
        blocks += sorted(p.name for p in RAW.iterdir() if p.is_dir() and fnmatch.fnmatch(p.name, a.glob)
                         and (a.mode == "pilot" or BLOCK_RE.match(p.name)))
    if not blocks:
        ap.error("no blocks given")
    return pilot(blocks) if a.mode == "pilot" else block(blocks)


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
