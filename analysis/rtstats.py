"""Parsers and summary statistics for one run directory. Standard library only.

Every number this module returns is computed from a file under data/raw/.
Where a value cannot be determined from the data (e.g. a percentile that
falls into cyclictest's histogram overflow), it is returned as a string
starting with ">=" or as None, never estimated.
"""
from __future__ import annotations

import csv
import math
import statistics
from dataclasses import dataclass
from pathlib import Path

TAILS = (0.99, 0.999, 0.9999)


# --- generic ---------------------------------------------------------------------

def quantile_sorted(xs: list[float], q: float) -> float:
    """Nearest-rank quantile (no interpolation): the smallest value with at
    least q of the samples at or below it. Reported tails are real samples."""
    if not xs:
        raise ValueError("no samples")
    k = max(0, math.ceil(q * len(xs)) - 1)
    return xs[k]


def tail_summary(xs: list[float], prefix: str) -> dict[str, float]:
    s = sorted(xs)
    out = {f"{prefix}_n": len(s), f"{prefix}_min": s[0], f"{prefix}_median": quantile_sorted(s, 0.5),
           f"{prefix}_max": s[-1], f"{prefix}_std": statistics.pstdev(s)}
    for q in TAILS:
        out[f"{prefix}_p{q * 100:g}"] = quantile_sorted(s, q)
    return out


def read_env(path: Path) -> dict[str, str]:
    """manifest.env: plain KEY=value lines; values may contain '#' (e.g. uname -v)."""
    env = {}
    for line in path.read_text().splitlines():
        if "=" in line:
            k, v = line.split("=", 1)
            env[k] = v
    return env


def read_params(path: Path) -> dict[str, str]:
    """params.env: shell syntax with comments and quotes."""
    params = {}
    for line in path.read_text().splitlines():
        line = line.split("#", 1)[0].strip()
        if "=" in line:
            k, v = line.split("=", 1)
            params[k.strip()] = v.strip().strip('"')
    return params


# --- cyclictest -h histogram (-q output) ------------------------------------------

@dataclass
class CyclictestHist:
    bucket_us: list[int]           # bucket index = latency in us
    counts: list[list[int]]        # counts[thread][bucket]
    max_us: list[int]              # exact per-thread maxima reported by cyclictest
    overflows: list[int]           # samples above the last bucket, per thread

    @property
    def threads(self) -> int:
        return len(self.max_us)


def parse_cyclictest_hist(path: Path) -> CyclictestHist:
    buckets, counts, maxes, overflows = [], [], [], []
    for line in path.read_text().splitlines():
        line = line.strip()
        if not line:
            continue
        if line.startswith("#"):
            key, _, rest = line[1:].partition(":")
            vals = [int(v) for v in rest.split()] if rest.strip() else []
            if key.strip() == "Max Latencies":
                maxes = vals
            elif key.strip() == "Histogram Overflows":
                overflows = vals
            continue
        parts = line.split()
        if parts and parts[0].isdigit():
            buckets.append(int(parts[0]))
            row = [int(v) for v in parts[1:]]
            if not counts:
                counts = [[] for _ in row]
            for t, v in enumerate(row):
                counts[t].append(v)
    if not buckets or not maxes:
        raise ValueError(f"{path}: not a cyclictest -h histogram")
    if not overflows:
        overflows = [0] * len(maxes)
    return CyclictestHist(buckets, counts, maxes, overflows)


def cyclictest_cpu_percentile(h: CyclictestHist, cpu: int, q: float) -> int | str:
    """Percentile q (e.g. 0.9999) of one thread's histogram column (with -S, thread i = CPU i),
    by the same nearest-rank rule as cyclictest_summary. A percentile inside the overflow region
    is '>=<last bucket + 1>'. Added 2026-12-02 for E5a (paper/e5a-isolation-rule.md)."""
    col = h.counts[cpu]
    total = sum(col) + h.overflows[cpu]
    need = math.ceil(q * total)
    acc = 0
    for b, c in zip(h.bucket_us, col):
        acc += c
        if acc >= need:
            return b
    return f">={h.bucket_us[-1] + 1}"


def cyclictest_summary(h: CyclictestHist) -> dict[str, object]:
    """All threads pooled (one thread per CPU, -S). Percentiles from the
    histogram; a percentile inside the overflow region is reported as
    '>=<last bucket + 1>' because its exact value is not in the data."""
    merged = [sum(h.counts[t][i] for t in range(h.threads)) for i in range(len(h.bucket_us))]
    over = sum(h.overflows)
    # cyclictest's "# Total:" line counts only samples inside the histogram;
    # overflows are extra (verified against rt-tests 2.5 output: Total +
    # Histogram Overflows == bucket sum + overflows). True sample count:
    total = sum(merged) + over
    out: dict[str, object] = {"ct_samples": total, "ct_overflows": over,
                              "ct_max_us": max(h.max_us),
                              "ct_max_per_cpu_us": " ".join(map(str, h.max_us))}
    for q in TAILS:
        need = math.ceil(q * total)
        acc, val = 0, f">={h.bucket_us[-1] + 1}"
        for b, c in zip(h.bucket_us, merged):
            acc += c
            if acc >= need:
                val = b
                break
        out[f"ct_p{q * 100:g}_us"] = val
    return out


# --- ROS 2 loop and sink ------------------------------------------------------------

def ros2_summary(loop_csv: Path, sink_csv: Path, period_us: int) -> dict[str, object]:
    wake_lat, periods, cycles, prev = [], [], 0, None
    sent_steady = set()
    with loop_csv.open() as f:
        for row in csv.DictReader(f):
            cycles += 1
            w = int(row["wake_ns"])
            if row["warmup"] == "0":
                wake_lat.append((w - int(row["deadline_ns"])) / 1000.0)
                sent_steady.add(w)
                if prev is not None:
                    periods.append((w - prev) / 1000.0)
            prev = w if row["warmup"] == "0" else None
    jitter = [abs(p - period_us) for p in periods]

    pubsub, received = [], 0
    with sink_csv.open() as f:
        for row in csv.DictReader(f):
            received += 1
            s = int(row["sent_ns"])
            if s in sent_steady:
                pubsub.append((int(row["recv_ns"]) - s) / 1000.0)

    out: dict[str, object] = {"ros_cycles": cycles, "ros_received": received,
                              "ros_lost": cycles - received}
    out.update(tail_summary(wake_lat, "ros_wake_us"))
    out.update(tail_summary(jitter, "ros_absjitter_us"))
    out["ros_period_std_us"] = statistics.pstdev(periods)
    out.update(tail_summary(pubsub, "ros_pubsub_us"))
    return out


# --- logic analyser (sigrok VCD, one channel) -----------------------------------

_UNIT_NS = {"s": 10**9, "ms": 10**6, "us": 10**3, "ns": 1, "ps": 1e-3, "fs": 1e-6}


def vcd_edges_ns(path: Path) -> list[int]:
    """Timestamps (ns) of every value change on the single captured channel.
    Token-based, so header sections may span lines. The first value after
    $enddefinitions is the initial state, not an edge."""
    tokens = path.read_text().split()
    i, scale_ns = 0, None
    while i < len(tokens) and tokens[i] != "$enddefinitions":
        if tokens[i] == "$timescale":
            spec = []
            i += 1
            while tokens[i] != "$end":
                spec.append(tokens[i]); i += 1
            spec_s = "".join(spec)
            num = "".join(ch for ch in spec_s if ch.isdigit())
            scale_ns = int(num) * _UNIT_NS[spec_s[len(num):]]
        i += 1
    if scale_ns is None:
        raise ValueError(f"{path}: no $timescale")
    t, changes = 0, []
    for tok in tokens[i + 2:]:            # skip "$enddefinitions $end"
        if tok.startswith("#"):
            t = int(tok[1:])
        elif tok[0] in "01xXzZ":
            changes.append(t)
        # $dumpvars / $end and other keywords carry no value changes
    edges = changes[1:]                   # drop the initial state
    return [int(e * scale_ns) for e in edges]


def logic_summary(vcd: Path, period_us: int, settle_s: int) -> dict[str, object]:
    edges = vcd_edges_ns(vcd)
    if len(edges) < 3:
        return {"la_edges": len(edges)}
    t0 = edges[0] + settle_s * 10**9
    steady = [e for e in edges if e >= t0]
    periods = [(b - a) / 1000.0 for a, b in zip(steady, steady[1:])]
    out: dict[str, object] = {"la_edges": len(edges)}
    if len(periods) < 2:
        out["la_note"] = f"capture shorter than settle window ({settle_s} s)"
        return out
    out.update(tail_summary([abs(p - period_us) for p in periods], "la_absjitter_us"))
    out["la_period_std_us"] = statistics.pstdev(periods)
    return out


# --- throughput (stress-ng) ------------------------------------------------------

def stress_summary(path: Path, phase: str) -> dict[str, float]:
    """stress-ng --metrics-brief: bogo ops/s (real time) per stressor, the RQ2 throughput figure.
    Lines look like 'stress-ng: metrc: [pid] cpu  71983  602.16  1692.57  12.48  119.54  42.22'
    (stressor, bogo ops, real s, usr s, sys s, bogo ops/s real time, bogo ops/s usr+sys)."""
    out: dict[str, float] = {}
    for line in path.read_text(errors="replace").splitlines():
        if "metrc:" not in line:
            continue
        f = line.split("]", 1)[-1].split()
        if len(f) == 7 and f[0] in ("cpu", "vm", "iomix"):
            try:
                out[f"bogo_s_{f[0]}_{phase}"] = float(f[5])
            except ValueError:
                pass
    return out


# --- watchdog telemetry ----------------------------------------------------------

def watchdog_summary(csv_path: Path, env: dict[str, str], phase_s: int) -> dict[str, object]:
    rows = list(csv.DictReader(csv_path.open()))
    rows = [r for r in rows if r["temp_mC"]]
    p1 = int(env["phase1_start_wall_ns"])
    # Recorded end of phase 2 when present (harness >= 2026-10-11); older runs: nominal.
    end = int(env["phase2_end_wall_ns"]) if "phase2_end_wall_ns" in env else p1 + 2 * phase_s * 10**9
    meas = [r for r in rows if p1 <= int(r["t_wall_ns"]) <= end]
    out: dict[str, object] = {"wd_samples": len(meas)}
    if not meas:
        return out
    out["temp_max_C"] = max(int(r["temp_mC"]) for r in meas) / 1000
    # Firmware throttle-related flags (vcgencmd get_throttled): bits 1-3 = arm frequency capped /
    # currently throttled / soft temperature limit active; bits 17-19 = the same "has occurred".
    # Counting only bit 2 missed a run whose only event was the soft temperature limit
    # (0x80000, pilot-stress100-throttled-1, 2026-10-11).
    # Bits 16-19 are sticky since boot: one already set at the start of the run is an earlier
    # run's event, so only sticky bits newly set relative to throttled_before count (2026-10-14).
    # With a sticky bit preset, a new event of that kind is invisible unless a poll catches the
    # matching "currently" bit; sticky_preset flags such runs.
    before = int(env.get("throttled_before", "0x0"), 16)
    out["sticky_preset"] = bool(before & 0xF0000)

    def run_flags(r: dict[str, str]) -> int:
        t = int(r["throttled"], 16)
        return (t & 0xF) | (t & ~before & 0xF0000)

    thermal_mask = 0x0E | 0xE0000
    first = next((r for r in meas if run_flags(r) & thermal_mask), None)
    out["time_to_first_throttle_s"] = None if first is None else (int(first["t_wall_ns"]) - p1) / 1e9
    first_cur = next((r for r in meas if run_flags(r) & 0x4), None)  # bit 2 only
    out["time_to_currently_throttled_s"] = None if first_cur is None else (int(first_cur["t_wall_ns"]) - p1) / 1e9
    seen = 0
    for r in meas:
        seen |= run_flags(r)
    out["throttled_flags_seen"] = hex(seen)
    last = [r for r in meas if int(r["t_wall_ns"]) >= end - 120 * 10**9]
    if last:
        out["arm_mhz_last120s_median"] = statistics.median(int(r["arm_hz"]) for r in last) / 1e6
    # E4 (paper/e4-throttling-rule.md): lowest watchdog ARM clock in the measured phases.
    out["arm_mhz_meas_min"] = min(int(r["arm_hz"]) for r in meas) / 1e6
    # Energy: battery-side power (limitation 1). Only meaningful on battery power
    # (charger unplugged); flagged so the caller can drop it otherwise.
    # None = no valid gauge readings: unknown, NOT "on battery". A real pack reads
    # ~12-17 V; with the HAT absent something at 0x2d answered with all zeros
    # (2026-10-11), so bat_mV == 0 counts as "no gauge" too.
    gauge = [r for r in meas if r["bat_mV"] not in ("", "0")]
    out["on_battery"] = None if not gauge else all(r["vbus_mV"] == "0" for r in gauge)
    # mV * mA = uW; trapezoid over seconds gives uJ.
    pts = [(int(r["t_wall_ns"]), int(r["bat_mV"]) * int(r["bat_mA"])) for r in gauge if r["bat_mA"]]
    out["fan_rpm_median"] = (statistics.median(int(r["fan_rpm"]) for r in meas if r["fan_rpm"])
                             if any(r["fan_rpm"] for r in meas) else None)
    if len(pts) > 1:
        energy_uj = 0.0
        for (t1, w1), (t2, w2) in zip(pts, pts[1:]):
            energy_uj += (w1 + w2) / 2 * (t2 - t1) / 1e9
        out["bat_energy_J"] = -energy_uj / 1e6  # discharge current is negative -> positive energy drawn
        out["bat_min_mV"] = min(int(r["bat_mV"]) for r in gauge)
    # Deviation D2 (charger connected; watchdog logs vbus_mA): system input power = VBUS power minus
    # the power going into the pack (pack current > 0 = charging), so charging is not counted as
    # system draw and a discharging pack is. Includes the HAT's conversion losses (limitation 1).
    sp = [(int(r["t_wall_ns"]), int(r["vbus_mV"]) * int(r["vbus_mA"]) - int(r["bat_mV"]) * int(r["bat_mA"]),
           abs(int(r["bat_mV"]) * int(r["bat_mA"])))
          for r in gauge if r.get("vbus_mA") and r["bat_mA"] and r["vbus_mV"]]
    if len(sp) > 1:
        e_uj = sum((w1 + w2) / 2 * (t2 - t1) / 1e9 for (t1, w1, _), (t2, w2, _) in zip(sp, sp[1:]))
        span_s = (sp[-1][0] - sp[0][0]) / 1e9
        out["sys_energy_J"] = e_uj / 1e6
        out["sys_power_W_mean"] = e_uj / 1e6 / span_s if span_s > 0 else None
        out["pack_power_share"] = statistics.fmean(p for _, _, p in sp) / statistics.fmean(w for _, w, _ in sp)
        for ph in ("1", "2"):   # per measured phase, for energy per unit of work (paper/energy-rule.md)
            a, b = env.get(f"phase{ph}_start_wall_ns"), env.get(f"phase{ph}_end_wall_ns")
            if a and b:
                w = [x for t, x, _ in sp if int(a) <= t <= int(b)]
                if w:
                    out[f"sys_power_W_p{ph}"] = statistics.fmean(w) / 1e6
    return out
