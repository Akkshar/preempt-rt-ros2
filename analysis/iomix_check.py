#!/usr/bin/env python3
"""iomix check analysis, following paper/iomix-check-rule.md (check 1), with --rule2
paper/iomix-check2-rule.md (check 2), or with --rule3 paper/e3-transport-rule.md (E3 part 1:
variants A, S = shared memory only, U = UDP only, C). Each rule was written before its own data.

    python3 analysis/iomix_check.py data/raw/iomix-check-<id> [--rule2 | --rule3]
    python3 analysis/iomix_check.py data/raw/e3-pilot-<id> --rule3 --gate   (E3 pilot gate only)
    -> data/derived/<id>.md and .csv
"""
from __future__ import annotations

import csv
import re
import statistics
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
ROW = re.compile(r"metrc: \[\d+\]\s+(cpu|vm|iomix)\s+(\d+)\s+([\d.]+)\s+([\d.]+)\s+([\d.]+)")
CAMPAIGN_RT_P2_COOLED = (2741, 3052)     # data/derived/stress-breakdown.md, ops per CPU s, min-max
CAMPAIGN_OTHER_P2_COOLED_MEDIANS = (4967, 4936)   # VOLUNTARY, PREEMPT (stress-breakdown.md)
EFFECT_FRAC = 0.10   # rule 2 step 1: A median <= (1 - EFFECT_FRAC) x min(other kernels)
THRESHOLD_FRAC = 0.10
VARIANTS = {"A": "stress + ROS 2, middleware FIFO 45 (as campaign)",
            "B": "stress + ROS 2, middleware normal priority", "C": "stress alone"}
VARIANTS3 = {"A": "stress + ROS 2, default transports (as campaign)",
             "S": "stress + ROS 2, shared memory only", "U": "stress + ROS 2, UDPv4 only",
             "X": "stress + ROS 2, XML profile: shared memory only",
             "Y": "stress + ROS 2, XML profile: UDPv4 loopback only",
             "D": "stress + ROS 2, discovery SUBNET, default transports",
             "V": "stress + ROS 2, discovery SUBNET, shared memory only",
             "W": "stress + ROS 2, discovery SUBNET, UDPv4 only",
             "C": "stress alone"}
# (reference, shared-memory variant, UDP variant) per method; gate preference order xml, subnet, env
METHODS = {"xml": ("A", "X", "Y"), "subnet": ("D", "V", "W"), "env": ("A", "S", "U")}
# E3 pilot gate (paper/e3-transport-rule.md)
GATE_S_FACTOR, GATE_S_PLUS = 2.0, 5.0     # S NET_RX/s <= 2 x C + 5
GATE_U_FACTOR = 10.0                      # U NET_RX/s >= 10 x A
GATE_DELIVERED = 0.99                     # S, U: sink rows >= 99 % of loop cycles


def rows(path: Path) -> int:
    """Data rows of a CSV with one header line (0 if missing)."""
    if not path.exists():
        return 0
    with path.open("rb") as f:
        return max(sum(1 for _ in f) - 1, 0)


def gate_method(by: dict[str, list[dict]], method: str) -> tuple[list[str], bool | None]:
    """Gate for one method; (lines, passed) with passed None if its variants are not all present."""
    ref, shm, udp = METHODS[method]

    def rate(v: str) -> float | None:
        rs = [r["netrx_per_s"] for r in by.get(v, []) if r.get("netrx_per_s") is not None]
        return statistics.median(rs) if rs else None
    a, s, u, c = rate(ref), rate(shm), rate(udp), rate("C")
    if None in (a, s, u, c):
        return [], None
    ok_s = s <= GATE_S_FACTOR * c + GATE_S_PLUS
    ok_u = u >= GATE_U_FACTOR * a
    dl = {v: min(r["delivered_frac"] for r in by[v]) for v in (shm, udp)}
    ok_m = all(x >= GATE_DELIVERED for x in dl.values())
    ok = ok_s and ok_u and ok_m
    return [f"### Method {method} (reference {ref}, shared memory {shm}, UDP {udp})",
            f"NET_RX softirqs per second: {ref} {a:.1f}, {shm} {s:.1f}, {udp} {u:.1f}, C {c:.1f}",
            f"1. {shm} takes effect: {shm} {s:.1f} {'<=' if ok_s else '>'} {GATE_S_FACTOR:g} x C + {GATE_S_PLUS:g} = "
            f"{GATE_S_FACTOR * c + GATE_S_PLUS:.1f} -> {'pass' if ok_s else 'FAIL'}",
            f"2. {udp} takes effect: {udp} {u:.1f} {'>=' if ok_u else '<'} {GATE_U_FACTOR:g} x {ref} = "
            f"{GATE_U_FACTOR * a:.1f} -> {'pass' if ok_u else 'FAIL'}",
            f"3. Messages flow: delivered {shm} {dl[shm]:.4f}, {udp} {dl[udp]:.4f} (need >= {GATE_DELIVERED}) "
            f"-> {'pass' if ok_m else 'FAIL'}",
            f"Method {method}: {'pass' if ok else 'FAIL'}", ""], ok


def gate(by: dict[str, list[dict]]) -> list[str]:
    """E3 pilot gate over every method whose variants are present. The last line is
    'GATE PASS (<method>)' for the first passing method in METHODS order, or 'GATE FAIL'."""
    out, chosen = [], None
    for m in METHODS:
        lines, ok = gate_method(by, m)
        out += lines
        if ok and chosen is None:
            chosen = m
    if not out:
        return ["Pilot gate: no method has all its variants", "GATE FAIL (incomplete)"]
    out.append(f"GATE PASS ({chosen})" if chosen else "GATE FAIL")
    return out


def stress(path: Path) -> dict[str, dict[str, float]]:
    out = {}
    for line in path.read_text(errors="replace").splitlines():
        m = ROW.search(line)
        if m:
            ops, real, usr, sy = (float(m[i]) for i in range(2, 6))
            cpu = usr + sy
            out[m[1]] = {"ops_per_real_s": ops / real, "cpu_share": cpu / real,
                         "ops_per_cpu_s": ops / cpu if cpu else float("nan"), "sys_frac": sy / cpu if cpu else float("nan")}
    return out


def softirqs(path: Path) -> dict[str, int]:
    lines = path.read_text().splitlines()
    return {l.split(":")[0].strip(): sum(int(x) for x in l.split(":")[1].split()) for l in lines[1:] if ":" in l}


def cputime_s(t: str) -> int:
    parts = t.split("-")
    days = int(parts[0]) if len(parts) == 2 else 0
    h, m, s = (int(x) for x in parts[-1].split(":"))
    return days * 86400 + h * 3600 + m * 60 + s


def kthread_cpu(path: Path) -> dict[str, int]:
    """CPU seconds per kernel-thread family (ksoftirqd, irq/*, kworker, rcu*), summed over threads."""
    fam: dict[str, int] = {}
    for line in path.read_text().splitlines():
        f = line.split(None, 5)
        if len(f) < 6:
            continue
        comm = f[5]
        key = ("ksoftirqd" if comm.startswith("ksoftirqd") else "irq threads" if comm.startswith("irq/")
               else "kworker" if comm.startswith("kworker") else "rcu" if comm.startswith("rcu") else None)
        if key:
            fam[key] = fam.get(key, 0) + cputime_s(f[4])
    return fam


def rng(v: list[float]) -> tuple[float, float]:
    return min(v), max(v)


def differs(a: list[float], b: list[float], ref_median: float) -> bool:
    (alo, ahi), (blo, bhi) = rng(a), rng(b)
    no_overlap = ahi < blo or bhi < alo
    return no_overlap and abs(statistics.median(a) - statistics.median(b)) >= THRESHOLD_FRAC * ref_median


def decide_rule3(ops: dict[str, list[float]], method: str = "env") -> list[str]:
    """paper/e3-transport-rule.md steps 1-3 (fixed before the data); E3-D1: the method's shared-memory
    and UDP variants are compared with the method's reference; step 1 always uses A."""
    ref, shm, udp = METHODS[method]
    if not all(ops.get(v) for v in {"A", ref, shm, udp, "C"}):
        return ["Incomplete: not every variant has runs; no conclusion."]
    mA = statistics.median(ops["A"])
    limit = (1 - EFFECT_FRAC) * min(CAMPAIGN_OTHER_P2_COOLED_MEDIANS)
    present = mA <= limit
    out = [f"1. Effect present: A median {mA:.0f} {'<=' if present else '>'} {limit:.0f} "
           f"(0.9 x {min(CAMPAIGN_OTHER_P2_COOLED_MEDIANS)}) -> "
           f"{'interpretable' if present else 'effect not present in this session; nothing below is concluded'}."]
    if not present:
        return out
    thr = THRESHOLD_FRAC * mA
    mR = statistics.median(ops[ref])

    def cmp(v: str, base: str, mb: float) -> str:
        d = differs(ops[base], ops[v], mA)
        m = statistics.median(ops[v])
        r = ("above" if m > mb else "below") if d else "like"
        out.append(f"2. {v} vs {base}: {'differ' if d else 'no detectable difference'} "
                   f"({v} median {m:.0f}, {base} {mb:.0f}, threshold {thr:.0f}) -> {v} {r} {base}.")
        return r
    s, u = cmp(shm, ref, mR), cmp(udp, ref, mR)
    c = cmp("C", "A", mA)
    if ref != "A":
        out.append(f"   {ref} vs A (range alone, descriptive): {ref} {cmp(ref, 'A', mA)} A.")
    S, U, R = shm, udp, ref
    if s == "above" and u == "like":
        reading = (f"{S} above {R} and {U} like {R}: under shared memory only the slowdown shrinks; "
                   "the UDP/network path is implicated.")
    elif u == "below" and s == "like":
        reading = (f"{U} below {R} and {S} like {R}: under UDP only the slowdown grows; the network path adds "
                   "to it but is not needed for it.")
    elif s == "like" and u == "like":
        reading = (f"{S} like {R} and {U} like {R}: the slowdown does not follow the transport; it comes from "
                   "the ROS 2 workload itself, not the data path.")
    else:
        reading = f"Other pattern ({S} {s} {R}, {U} {u} {R}): reported as observed, without a causal reading."
    out.append(f"3. Interpretation (fixed before the data): {reading}")
    out.append(f"   C vs A (repeat of check 2): C {c} A.")
    return out


def decide_part2(ops: dict[str, list[float]], by: dict[str, list[dict]],
                 part1: dict[str, list[float]] | None = None) -> list[str]:
    """paper/e3-part2-rule.md steps 0-4 (fixed before part 2's data): the subnet sequence on PREEMPT.
    Unlike part 1, steps 2-3 are reported whether or not the slowdown is present."""
    if not all(ops.get(v) for v in ("A", "D", "V", "W", "C")):
        return ["Incomplete: not every variant has runs; no conclusion."]
    gl, gate_ok = gate_method(by, "subnet")
    out = ["0. Gate on part 2's own data (pilot-2 conditions, medians):"] + [f"   {x}" for x in gl if x]
    mA = statistics.median(ops["A"])
    limit = (1 - EFFECT_FRAC) * min(CAMPAIGN_OTHER_P2_COOLED_MEDIANS)
    present = mA <= limit
    out.append(f"1. Slowdown on PREEMPT: A median {mA:.0f} {'<=' if present else '>'} {limit:.0f} "
               f"(0.9 x {min(CAMPAIGN_OTHER_P2_COOLED_MEDIANS)}) -> "
               f"{'present on PREEMPT in this session' if present else 'absent on PREEMPT (the expected result)'}.")
    thr = THRESHOLD_FRAC * mA

    def cmp(step: str, v: str, base: str) -> str:
        d = differs(ops[base], ops[v], mA)
        m, mb = statistics.median(ops[v]), statistics.median(ops[base])
        r = ("above" if m > mb else "below") if d else "like"
        out.append(f"{step} {v} vs {base}: {'differ' if d else 'no detectable difference'} "
                   f"({v} median {m:.0f}, {base} {mb:.0f}, threshold {thr:.0f}) -> {v} {r} {base}.")
        return r
    c = cmp("2.", "C", "A")
    out.append(f"   C vs A on PREEMPT: C {c} A.")
    v, w = cmp("3.", "V", "D"), cmp("3.", "W", "D")
    if not gate_ok:
        out.append(f"3. Gate failed on part 2's data: V {v} D, W {w} D reported as observed, without a reading.")
    elif v == "like" and w == "like":
        out.append("3. Reading (fixed before the data): V like D and W like D: on PREEMPT, iomix's cost does "
                   "not depend on the transport.")
    elif w == "below" and v == "like":
        out.append("3. Reading (fixed before the data): W below D and V like D: on PREEMPT the UDP path costs "
                   "iomix CPU time, as network softirq work would on any kernel; not specific to RT.")
    elif v == "above" and w == "like":
        out.append("3. Reading (fixed before the data): V above D and W like D: shared memory only lowers "
                   "iomix's cost on PREEMPT.")
    else:
        out.append(f"3. Other pattern (V {v} D, W {w} D): reported as observed, without a reading.")
    if part1:
        out += ["", "4. RT (part 1) against PREEMPT (part 2), descriptive only: different sessions, not "
                "interleaved; no rule applied.", "",
                "| variant | RT part 1 median (min-max) | PREEMPT part 2 median (min-max) |", "|---|---|---|"]
        for x in ("A", "D", "V", "W", "C"):
            p1 = part1.get(x) or []
            c1 = f"{statistics.median(p1):.0f} ({min(p1):.0f}-{max(p1):.0f})" if p1 else "n/a"
            p2 = ops[x]
            out.append(f"| {x} | {c1} | {statistics.median(p2):.0f} ({min(p2):.0f}-{max(p2):.0f}) |")
    else:
        out.append("4. RT against PREEMPT: no --part1 directory given; side-by-side not shown.")
    return out


def load_runs(root: Path) -> list[dict]:
    runs = []
    for d in sorted(p for p in root.iterdir() if p.is_dir() and re.match(r"\d\d-[ABCSUXYDVW]$", p.name)):
        env = dict(l.split("=", 1) for l in (d / "run.env").read_text().splitlines() if "=" in l)
        s = stress(d / "stress.txt")
        if "iomix" not in s:
            continue
        r = {"run": d.name, "variant": d.name[-1]}
        for st in ("iomix", "cpu", "vm"):
            for k, v in s.get(st, {}).items():
                r[f"{st}_{k}"] = v
        b, a = softirqs(d / "softirqs-before.txt"), softirqs(d / "softirqs-after.txt")
        for k in a:
            r[f"softirq_{k}"] = a[k] - b.get(k, 0)
        kb, ka = kthread_cpu(d / "threads-before.txt"), kthread_cpu(d / "threads-after.txt")
        for k in ka:
            r[f"kcpu_s_{k}"] = ka[k] - kb.get(k, 0)
        mon = [x for x in csv.DictReader((d / "monitor.csv").open())]
        r["temp_max_C"] = max(int(x["temp_mC"]) for x in mon) / 1000
        r["arm_min_MHz"] = min(int(x["arm_khz"]) for x in mon) / 1000
        r["throttled_after"] = (d / "throttled-after.txt").read_text().strip()
        r["start_temp_C"] = int(env.get("start_temp_mC", 0)) / 1000
        r["transports"] = env.get("fastdds_builtin_transports", "default")
        if "start_wall_ns" in env and "end_wall_ns" in env:
            dur = (int(env["end_wall_ns"]) - int(env["start_wall_ns"])) / 1e9
            r["window_s"] = dur
            r["netrx_per_s"] = r.get("softirq_NET_RX", 0) / dur if dur > 0 else None
        loop_n = rows(d / "ros2-loop.csv")
        if loop_n:
            r["loop_cycles"] = loop_n
            r["sink_msgs"] = rows(d / "ros2-sink.csv")
            r["delivered_frac"] = r["sink_msgs"] / loop_n
        runs.append(r)
    return runs


def main() -> int:
    root = Path(sys.argv[1])
    rule2 = "--rule2" in sys.argv[2:]
    rule3 = "--rule3" in sys.argv[2:]
    gate_only = "--gate" in sys.argv[2:]
    method = sys.argv[sys.argv.index("--method") + 1] if "--method" in sys.argv else "env"
    if method not in METHODS:
        sys.exit(f"--method must be one of {', '.join(METHODS)}")
    kernel = sys.argv[sys.argv.index("--kernel") + 1] if "--kernel" in sys.argv else "rt"
    if kernel not in ("rt", "preempt") or (kernel == "preempt" and not (rule3 and method == "subnet")):
        sys.exit("--kernel preempt needs --rule3 --method subnet (paper/e3-part2-rule.md)")
    part1_dir = Path(sys.argv[sys.argv.index("--part1") + 1]) if "--part1" in sys.argv else None
    variants = VARIANTS3 if rule3 else VARIANTS
    runs = load_runs(root)
    name = root.name
    out_csv = REPO / "data/derived" / f"{name}.csv"
    cols: list[str] = []
    for r in runs:
        cols += [k for k in r if k not in cols]
    with out_csv.open("w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=cols); w.writeheader(); w.writerows(runs)

    if rule3:   # show only the variants this run directory has
        variants = {v: d for v, d in variants.items() if any(r["variant"] == v for r in runs)}
    by = {v: [r for r in runs if r["variant"] == v] for v in variants}
    ops = {v: [r["iomix_ops_per_cpu_s"] for r in rs] for v, rs in by.items()}
    if gate_only:
        lines = [f"# E3 pilot gate: {name}", "", "Rule: `paper/e3-transport-rule.md` (pilot gate; E3-D1).", ""] + gate(by)
        md = REPO / "data/derived" / f"{name}.md"
        md.write_text("\n".join(lines) + "\n", encoding="utf-8")
        print("\n".join(lines)); print(f"-> {out_csv}\n-> {md}")
        return 0 if lines[-1].startswith("GATE PASS") else 3
    rule_doc = ("paper/e3-part2-rule.md" if kernel == "preempt" else "paper/e3-transport-rule.md" if rule3
                else "paper/iomix-check2-rule.md" if rule2 else "paper/iomix-check-rule.md")
    flag = (f" --rule3 --method {method}" if rule3 and method != "env" else " --rule3" if rule3
            else " --rule2" if rule2 else "")
    if kernel == "preempt":
        flag += " --kernel preempt" + (f" --part1 {part1_dir}" if part1_dir else "")
    L = [f"# iomix check: {name}", "", f"Rule: `{rule_doc}`. Script: `analysis/iomix_check.py`{flag} (written before the data).", "",
         "| variant | runs | iomix ops per CPU s, median (min-max) | iomix bogo-ops/s real | iomix CPU share | iomix sys frac | cpu sys frac | temp max C | ARM min MHz |",
         "|---|---|---|---|---|---|---|---|---|"]

    def med(rs, k, spec):
        v = [r[k] for r in rs if k in r]
        return f"{statistics.median(v):{spec}}" if v else "n/a"
    for v, desc in variants.items():
        rs = by[v]
        if not rs:
            L.append(f"| {v}: {desc} | 0 | n/a | | | | | | |"); continue
        lo, hi = rng(ops[v])
        L.append(f"| {v}: {desc} | {len(rs)} | {statistics.median(ops[v]):.0f} ({lo:.0f}-{hi:.0f}) | "
                 f"{med(rs, 'iomix_ops_per_real_s', '.1f')} | {med(rs, 'iomix_cpu_share', '.3f')} | "
                 f"{med(rs, 'iomix_sys_frac', '.3f')} | {med(rs, 'cpu_sys_frac', '.3f')} | "
                 f"{max(r['temp_max_C'] for r in rs):.1f} | {min(r['arm_min_MHz'] for r in rs):.0f} |")
    L += ["", "## Decisions (rule steps 0-4)" if kernel == "preempt" else "## Decisions (rule steps 1-3)", ""]
    if kernel == "preempt":
        p1 = None
        if part1_dir:
            p1r = load_runs(part1_dir)
            p1 = {v: [r["iomix_ops_per_cpu_s"] for r in p1r if r["variant"] == v] for v in "ADVWC"}
        L += decide_part2(ops, by, p1)
    elif rule3:
        L += decide_rule3(ops, method)
    elif not (ops["A"] and ops["B"] and ops["C"]):
        L.append("Incomplete: not every variant has runs; no conclusion.")
    else:
        mA = statistics.median(ops["A"])
        if rule2:
            limit = (1 - EFFECT_FRAC) * min(CAMPAIGN_OTHER_P2_COOLED_MEDIANS)
            repro = mA <= limit
            L.append(f"1. Effect present: A median {mA:.0f} {'<=' if repro else '>'} {limit:.0f} (0.9 x {min(CAMPAIGN_OTHER_P2_COOLED_MEDIANS)}) "
                     f"-> {'interpretable' if repro else 'effect not present in this session; nothing below is concluded'}.")
        else:
            lo, hi = CAMPAIGN_RT_P2_COOLED
            repro = lo <= mA <= hi
            L.append(f"1. Reproduction: A median {mA:.0f} {'within' if repro else 'OUTSIDE'} the campaign range {lo}-{hi} "
                     f"-> {'interpretable' if repro else 'setup did not reproduce the effect; nothing below is concluded'}.")
        if repro:
            ac = differs(ops["A"], ops["C"], mA)
            ab = differs(ops["A"], ops["B"], mA)
            L.append(f"2. A vs C: {'differ' if ac else 'no detectable difference'} "
                     f"(C median {statistics.median(ops['C']):.0f}, threshold {THRESHOLD_FRAC * mA:.0f}).")
            L.append(f"3. A vs B: {'differ' if ab else 'no detectable difference'} "
                     f"(B median {statistics.median(ops['B']):.0f}).")
    sk = sorted({k for r in runs for k in r if k.startswith("softirq_") or k.startswith("kcpu_s_")})
    if rule3:
        sk += ["netrx_per_s", "delivered_frac"]
    L += ["", "## Kernel work per run (descriptive, medians)", "",
          "| counter | " + " | ".join(variants) + " |", "|---|" + "---|" * len(variants)]
    for k in sk:
        spec = ".4f" if k == "delivered_frac" else ".1f" if k == "netrx_per_s" else ".0f"
        L.append(f"| {k} | " + " | ".join(med(by[v], k, spec) if by[v] else "n/a" for v in variants) + " |")
    md = REPO / "data/derived" / f"{name}.md"
    md.write_text("\n".join(L) + "\n", encoding="utf-8")
    print("\n".join(L)); print(f"-> {out_csv}\n-> {md}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
