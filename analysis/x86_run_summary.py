"""Summary of one x86 run directory (dry run or study run): status, temperatures, clock, throttling,
RAPL power, cyclictest and ROS 2 loop tails, stress-ng throughput. Descriptive only (no rule).
Reuses analysis/rtstats.py for the layers shared with the Pi.

Usage: python analysis/x86_run_summary.py <run_dir> [<out.md>]
"""
from __future__ import annotations

import csv
import statistics
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import rtstats  # noqa: E402


def watchdog(run: Path, env: dict[str, str]) -> list[str]:
    rows = list(csv.DictReader((run / "watchdog.csv").open()))
    rows = [r for r in rows if r.get("pkg_temp_mC")]
    p1s, p1e = int(env["phase1_start_wall_ns"]), int(env["phase1_end_wall_ns"])
    p2s, p2e = int(env["phase2_start_wall_ns"]), int(env["phase2_end_wall_ns"])
    out = [f"watchdog samples: {len(rows)}"]
    for name, a, b in (("phase 1", p1s, p1e), ("phase 2", p2s, p2e), ("before phase 1", 0, p1s)):
        s = [r for r in rows if a <= int(r["t_wall_ns"]) <= b]
        if not s:
            continue
        t = [int(r["pkg_temp_mC"]) / 1000 for r in s]
        f = [int(r["freq_mean_khz"]) / 1000 for r in s if r["freq_mean_khz"]]
        hot = sum(1 for x in t if x >= 95) / len(t)
        line = (f"{name}: {len(s)} samples; pkg temp median {statistics.median(t):.1f} C, max {max(t):.1f} C, "
                f">= 95 C in {100 * hot:.1f} % of samples; mean CPU clock median {statistics.median(f):.0f} MHz"
                f" (min {min(f):.0f}, max {max(f):.0f})")
        # RAPL package / psys average power over the window (counters in microjoules; no wrap in 60 s).
        for col in ("rapl_pkg_uj", "rapl_psys_uj"):
            e = [(int(r["t_wall_ns"]), int(r[col])) for r in s if r[col]]
            if len(e) > 1 and e[-1][1] >= e[0][1]:
                line += f"; {col[5:-3]} {((e[-1][1] - e[0][1]) / 1e6) / ((e[-1][0] - e[0][0]) / 1e9):.1f} W"
        out.append(line)
    thr = [int(r["core_throttle_total"]) for r in rows if r["core_throttle_total"]]
    pthr = [int(r["pkg_throttle"]) for r in rows if r["pkg_throttle"]]
    if thr:
        out.append(f"thermal throttle counters: core total {thr[0]} -> {thr[-1]}, package {pthr[0]} -> {pthr[-1]}")
    ev = [r["event"] for r in rows if r.get("event")]
    out.append(f"watchdog events: {sorted(set(ev)) or 'none'}")
    return out


def main(argv: list[str]) -> int:
    run = Path(argv[1])
    env = rtstats.read_env(run / "manifest.env")
    params = rtstats.read_params(run / "params-x86.env")
    L = [f"# x86 run summary: {run.name}", "",
         f"Script: `analysis/x86_run_summary.py`. Descriptive only.", "",
         f"- STATUS: {(run / 'STATUS').read_text().strip()}",
         f"- kernel {env.get('kernel')} ({env.get('uname_v')}); cmdline parity tokens present: "
         f"{all(t in env.get('cmdline', '') for t in params.get('REQUIRED_CMDLINE', '').split())}",
         f"- thp_enabled={env.get('thp_enabled')}, i915_loaded={env.get('i915_loaded')}, "
         f"compact_unevictable_allowed={env.get('compact_unevictable_allowed')}, rcu_normal={env.get('rcu_normal')}",
         f"- params: PHASE_DURATION_S={params.get('PHASE_DURATION_S')}, START_TEMP_MAX_C={params.get('START_TEMP_MAX_C')}, "
         f"ABORT_TEMP_C={params.get('ABORT_TEMP_C')} ({params.get('PARAMS_STATUS')}); start temp {int(env.get('start_temp_mC', 0)) / 1000:.1f} C, "
         f"cooldown wait {env.get('cooldown_wait_s')} s; logged-in users {env.get('logged_in_users_at_start')}",
         f"- AC at start/end: {env.get('ac_online_start')}/{env.get('ac_online_end')}; battery {env.get('battery_capacity_pct')} %, "
         f"charge limit {env.get('charge_end_threshold')}; online CPUs {env.get('online_cpus')}; no_turbo={env.get('no_turbo')}",
         "", "## Thermal and power", ""] + [f"- {x}" for x in watchdog(run, env)]
    h = rtstats.parse_cyclictest_hist(run / "cyclictest-hist.txt")
    c = rtstats.cyclictest_summary(h)
    L += ["", "## cyclictest (phase 1)", ""] + [f"- {k}: {v}" for k, v in c.items() if not isinstance(v, (list, dict))]
    period = int(params.get("LOOP_PERIOD_US", "1000"))
    r = rtstats.ros2_summary(run / "ros2-loop.csv", run / "ros2-sink.csv", period)
    L += ["", "## ROS 2 control loop (phase 2)", ""] + [f"- {k}: {v}" for k, v in r.items() if not isinstance(v, (list, dict))]
    for ph in ("1", "2"):
        s = rtstats.stress_summary(run / f"stress-phase{ph}.txt", ph)
        L += ["", f"## stress-ng phase {ph}", ""] + [f"- {k}: {v}" for k, v in s.items()]
    text = "\n".join(L) + "\n"
    if len(argv) > 2:
        Path(argv[2]).write_text(text, encoding="utf-8")
    print(text)
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv))
