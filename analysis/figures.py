#!/usr/bin/env python3
"""Paper figures from data/raw (distributions) and data/derived/runs.csv (per-run summaries).

    python3 analysis/figures.py                 # all blocks under data/raw
    python3 analysis/figures.py --raw <dir> --out <dir>   # e.g. a dry-run tree

Every plotted number is computed here from files under the raw root; nothing is typed in.
Each figure is written as PDF (paper) + PNG (preview) + CSV (the plotted values, which
doubles as the table view required for the light-aqua series, see palette notes below).

Design (dataviz method):
  * kernels are the categorical entities, fixed order VOLUNTARY, PREEMPT, RT -> slots 1-3
    of the reference palette (validated all-pairs, light mode: CVD dE >= 9.2, normal-vision
    dE >= 24.0; aqua is < 3:1 on white, so every series is also direct-labelled and has its
    own line style for grayscale print);
  * thermal condition is a facet (cooled | throttled), never a colour;
  * one y-axis per panel; different measures go in separate stacked panels;
  * latency tails as CCDF on log-log axes: P(latency > x).
"""
from __future__ import annotations

import argparse
import csv
import math
import re
import statistics
from array import array
from datetime import datetime, timezone
from collections import defaultdict
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
import matplotlib.ticker  # noqa: E402

import derive  # noqa: E402
import e5a_compare  # noqa: E402
import iomix_check  # noqa: E402
import rtstats  # noqa: E402

REPO = Path(__file__).resolve().parent.parent

KERNELS = [("voluntary", "VOLUNTARY", "#2a78d6", "-"),
           ("preempt",   "PREEMPT",   "#eb6834", "--"),
           ("rt",        "PREEMPT_RT", "#1baf7a", ":")]
CONDITIONS = ["cooled", "throttled"]
INK, INK2, MUTED, GRID, AXIS, SURFACE = "#0b0b0b", "#52514e", "#898781", "#e1e0d9", "#c3c2b7", "#fcfcfb"

plt.rcParams.update({
    "font.family": "sans-serif", "font.size": 8, "axes.titlesize": 8.5,
    "axes.edgecolor": AXIS, "axes.labelcolor": INK2, "xtick.color": MUTED, "ytick.color": MUTED,
    "axes.grid": True, "grid.color": GRID, "grid.linewidth": 0.5,
    "axes.spines.top": False, "axes.spines.right": False,
    "figure.facecolor": SURFACE, "axes.facecolor": SURFACE, "savefig.facecolor": SURFACE,
    "lines.linewidth": 1.4, "legend.frameon": False,
    # Embed fonts as TrueType (42), not matplotlib's default Type 3, which journals' PDF checks
    # flag (both styles; added 2026-12-05).
    "pdf.fonttype": 42, "ps.fonttype": 42,
})

# --style ieee (the IEEE Access version, paper/ieee-access): the IEEE Access template (2026-05-13)
# suggests Times, Helvetica, Arial, Cambria or Symbol in figures, with all fonts embedded, and no
# grey backgrounds. Liberation Sans is metric-compatible with Arial. Only the font and the
# background change; every plotted value is the same.
IEEE_STYLE = {
    "font.sans-serif": ["Liberation Sans", "Arial", "Helvetica", "DejaVu Sans"],
    "figure.facecolor": "white", "axes.facecolor": "white", "savefig.facecolor": "white",
    # Darker tick labels (the tick marks stay MUTED): the light grey read about 3.6:1 on white.
    "xtick.labelcolor": INK2, "ytick.labelcolor": INK2,
}

# E2 (paper/e2-patch-rule.md): two RT kernels. K612 keeps PREEMPT_RT's colour and dotted style;
# K66 is near-black dash-dot, so the pair differs in hue, lightness and line style.
E2_ARMS = [("k612", "K612 (merged model, 6.12)", "#1baf7a", ":"),
           ("k66", "K66 (out-of-tree patch, 6.6)", INK, "-.")]
E2_BLOCK = re.compile(r"e2-(k612|k66)-(cooled|throttled)-\d+")
# E3 (paper/e3-transport-rule.md, e3-part2-rule.md): the two main blocks, subnet method.
# E5a (paper/e5a-isolation-rule.md, amendment 1): reference (RT kernel out of the box) and tuned
# (CPU 3 isolated, loop pinned to it). Reference keeps PREEMPT_RT's colour and dotted style.
E5A_ARMS = [("a", "Reference (out of the box)", "#1baf7a", ":"),
            ("b", "Tuned (CPU 3 isolated, loop on CPU 3)", INK, "-.")]
E5A_BLOCK = re.compile(r"e5a-(a|b)-\d+")
E3_PARTS = [("e3-main-20261125T1946", "PREEMPT_RT (part 1)"), ("e3-part2-20261126T0634", "PREEMPT (part 2)")]
E3_VARIANTS = [("A", "A: campaign"), ("D", "D: SUBNET"), ("V", "V: shared memory"),
               ("W", "W: UDPv4"), ("C", "C: stress alone")]


def kernel_of(release: str) -> str | None:
    for key, *_ in KERNELS:
        if f"-{key}-" in release:
            return key
    return None


def valid_runs(raw: Path):
    """Yield (kernel, condition, run_dir) for every VALID run of the campaign blocks
    (raw/campaign-*/<run>/). The status is the effective one (derive.run_status: it honours the
    laptop's LA_INCOMPLETE / RULE1_VIOLATION markers); pilot and diagnostic blocks are left out."""
    for block in sorted(p for p in raw.iterdir() if p.is_dir() and p.name.startswith("campaign-")):
        for run in sorted(p for p in block.iterdir() if p.is_dir()):
            status = derive.run_status(run)[0] if (run / "STATUS").exists() else ""
            if status != "VALID" or not (run / "manifest.env").exists():
                continue
            env = rtstats.read_env(run / "manifest.env")
            k = kernel_of(env.get("kernel", ""))
            if k and env.get("condition") in CONDITIONS:
                yield k, env["condition"], run


def e2_runs(raw: Path):
    """Yield (arm, condition, run_dir) for every VALID run of the counted E2 blocks
    (e2-<k612|k66>-<cooled|throttled>-<n>; pilots never match). The run's own kernel must match
    the arm, and its condition the block name."""
    for block in sorted(p for p in raw.iterdir() if p.is_dir() and E2_BLOCK.fullmatch(p.name)):
        arm, cond = block.name.split("-")[1:3]
        for run in sorted(p for p in block.iterdir() if p.is_dir()):
            status = derive.run_status(run)[0] if (run / "STATUS").exists() else ""
            if status != "VALID" or not (run / "manifest.env").exists():
                continue
            env = rtstats.read_env(run / "manifest.env")
            kern = env.get("kernel", "")
            ok = kern == "6.12.105-rt-v2+" if arm == "k612" else kern.startswith("6.6.78-rt51")
            if ok and env.get("condition") == cond:
                yield arm, cond, run


def e5a_runs(raw: Path):
    """Yield (arm, 'cooled', run_dir) for every VALID run of the counted E5a blocks
    (e5a-<a|b>-<n>; pilots never match), with the same per-run checks as analysis/e5a_compare.py:
    RT kernel, cooled, and the command line and LOOP_CPU matching the arm."""
    for block in sorted(p for p in raw.iterdir() if p.is_dir() and E5A_BLOCK.fullmatch(p.name)):
        arm = block.name.split("-")[1]
        for run in sorted(p for p in block.iterdir() if p.is_dir()):
            status = derive.run_status(run)[0] if (run / "STATUS").exists() else ""
            if status != "VALID" or not (run / "manifest.env").exists():
                continue
            env = rtstats.read_env(run / "manifest.env")
            iso = e5a_compare.isolation_of(env.get("cmdline", ""))
            cpu = rtstats.read_params(run / "params.env").get("LOOP_CPU", "")
            ok = (iso is True and cpu == "3") if arm == "b" else (iso is False and cpu == "")
            if ok and env.get("kernel") == e5a_compare.RT and env.get("condition") == "cooled":
                yield arm, "cooled", run


def ccdf(values) -> tuple[list[float], list[float]]:
    """P(X >= x) at the sorted samples, thinned for plotting: about 200 points per decade of
    exceedance probability, plus every one of the last 1,000 samples, so the tail is exact."""
    s = sorted(values)
    n = len(s)
    keep = set(range(max(0, n - 1000), n))
    k = 0
    while True:
        i = n - round(n * 10 ** (-k / 200))   # exceedance probability from 1 down to 1/n
        if i >= n:
            break
        keep.add(max(i, 0))
        k += 1
    idx = sorted(keep)
    return [s[i] for i in idx], [(n - i) / n for i in idx]


def cyclictest_ccdf(h: rtstats.CyclictestHist) -> tuple[list[float], list[float]]:
    """CCDF from the pooled histogram; overflow mass ends the curve at the last bucket."""
    merged = [sum(h.counts[t][i] for t in range(h.threads)) for i in range(len(h.bucket_us))]
    total = sum(merged) + sum(h.overflows)
    xs, ys, above = [], [], total
    for b, c in zip(h.bucket_us, merged):
        if above <= 0:
            break
        xs.append(max(b, 1)); ys.append(above / total)
        above -= c
    return xs, ys


def save(fig, out: Path, name: str, rows: list[dict]) -> None:
    out.mkdir(parents=True, exist_ok=True)
    fig.savefig(out / f"{name}.pdf", bbox_inches="tight")
    fig.savefig(out / f"{name}.png", dpi=200, bbox_inches="tight")
    plt.close(fig)
    if rows:
        with (out / f"{name}.csv").open("w", newline="") as f:
            w = csv.DictWriter(f, fieldnames=list(rows[0]))
            w.writeheader(); w.writerows(rows)
    print(f"wrote {name}.pdf/.png/.csv")


def separate_labels(fig, anns: list, gap_px: float = 2.0) -> None:
    """Move end-of-line labels in one axis apart vertically if their boxes overlap (the tail
    curves can end at nearly the same point, e.g. PREEMPT and PREEMPT_RT throttled). Labels keep
    their x. Of two overlapping labels, the one whose curve ends further left moves below the
    other: its label would otherwise sit on the other curve's end (seen in Fig. 10(c),(d) and
    Fig. 9(b),(c), 2026-12-07). A label that a curve runs through is also moved down by its own
    height. Display-space pixels are converted to the annotation's offset points. Every pair is
    checked, not only neighbours in height: three labels ending at the same height can have the
    overlapping pair on either side of the third (seen in tail-loop, 2026-12-05)."""
    fig.canvas.draw()
    renderer = fig.canvas.get_renderer()
    px_per_pt = fig.dpi / 72.0
    for _ in range(4 * len(anns) ** 2):
        boxes = [(a.get_window_extent(renderer), a) for a in anns]
        pair = next(((a, b) for i, (ba, a) in enumerate(boxes) for bb, b in boxes[i + 1:]
                     if labels_overlap(*sorted((ba, bb), key=lambda bx: -bx.y1), gap_px)), None)
        if pair is not None:
            move, stay = sorted(pair, key=lambda a: a.xy[0])  # curve ending further left yields
            shift = (move.get_window_extent(renderer).y1 + gap_px
                     - stay.get_window_extent(renderer).y0) / px_per_pt
        else:
            move = next((a for a in anns if label_hits_line(a, renderer)), None)
            if move is None:
                return
            shift = (move.get_window_extent(renderer).height + gap_px) / px_per_pt
        x_off, y_off = move.xyann
        move.xyann = (x_off, y_off - shift)
        fig.canvas.draw()


def label_hits_line(ann, renderer) -> bool:
    """True if a curve other than the label's own runs through the label's box."""
    box = ann.get_window_extent(renderer)
    return any(line is not getattr(ann, "own_line", None) and
               line.get_transform().transform_path(line.get_path()).intersects_bbox(box, filled=False)
               for line in ann.axes.get_lines())


def labels_overlap(b_hi, b_lo, gap_px: float = 2.0) -> bool:
    """True if two label boxes (b_hi the higher) overlap or are closer than gap_px vertically."""
    return b_lo.x1 > b_hi.x0 and b_lo.x0 < b_hi.x1 and b_lo.y1 + gap_px > b_hi.y0


def keep_labels_inside(fig, end_labels: dict, gap_px: float = 2.0) -> None:
    """Widen the shared log axes until every end-of-line label sits inside its panel.
    separate_labels pushes overlapping labels down, so the lowest one could fall below the
    axis and run into the x tick labels (seen in tail-la, 2026-12-05): lower the y floor. A
    label past the right edge would run into the next panel: raise the x ceiling. Either step
    moves the curve ends, so the labels are separated again after each step."""
    if not end_labels:
        return
    ax = next(iter(end_labels))   # sharex and sharey: setting one panel's limits sets all
    for _ in range(20):
        fig.canvas.draw()
        renderer = fig.canvas.get_renderer()
        boxes = [(a_ax, a.get_window_extent(renderer)) for a_ax, anns in end_labels.items() for a in anns]
        low = max(b_ax.bbox.y0 + gap_px - b.y0 for b_ax, b in boxes)
        right = max(b.x1 - (b_ax.bbox.x1 - gap_px) for b_ax, b in boxes)
        if low <= 0 and right <= 0:
            return
        if low > 0:
            lo, hi = ax.get_ylim()
            ax.set_ylim(lo / 10 ** (1.2 * low * (math.log10(hi) - math.log10(lo)) / ax.bbox.height), hi)
        if right > 0:
            lo, hi = ax.get_xlim()
            ax.set_xlim(lo, hi * 10 ** (1.2 * right * (math.log10(hi) - math.log10(lo)) / ax.bbox.width))
        for anns in end_labels.values():
            separate_labels(fig, anns)
    print("warning: end-of-line labels still outside the panel after 20 steps")


def check_labels(fig, end_labels: dict, name: str) -> None:
    """Print a warning if any two end-of-line labels in a panel overlap, or one lies outside its
    panel. Run after the placement, so a figure that needs a look is named in the output."""
    fig.canvas.draw()
    renderer = fig.canvas.get_renderer()
    for ax, anns in end_labels.items():
        boxes = [a.get_window_extent(renderer) for a in anns]
        for i, b in enumerate(boxes):
            if b.y0 < ax.bbox.y0 or b.y1 > ax.bbox.y1 or b.x1 > ax.bbox.x1:
                print(f"warning: {name}: label {anns[i].get_text()!r} outside its panel")
            for j in range(i + 1, len(boxes)):
                hi, lo = (b, boxes[j]) if b.y1 >= boxes[j].y1 else (boxes[j], b)
                if labels_overlap(hi, lo, 0.0):
                    print(f"warning: {name}: labels {anns[i].get_text()!r} and {anns[j].get_text()!r} overlap")
            if label_hits_line(anns[i], renderer):
                print(f"warning: {name}: a curve runs through label {anns[i].get_text()!r}")


def fig_tail_ccdf(raw: Path, out: Path, layer: str, runs=None, arms=KERNELS, name: str | None = None,
                  conditions=CONDITIONS, cpu: int | None = None, width: float | None = None,
                  height: float = 2.6) -> None:
    """Fig: pooled latency CCDF per kernel, faceted by thermal condition.
    layer: 'kernel' (cyclictest), 'loop' (ROS 2 loop wake latency), 'la' (|period - 1 ms|, analyser).
    Default: the campaign's three kernels. E2: runs=e2_runs(raw), arms=E2_ARMS, name='e2-tail-<layer>'.
    E5a: runs=e5a_runs(raw), arms=E5A_ARMS, conditions=['cooled'] (one panel); cpu=3 draws the
    kernel layer from that CPU's histogram column only (the E5a kernel-layer metric)."""
    name = name or f"tail-{layer}"
    pooled: dict[tuple[str, str], array] = defaultdict(lambda: array("d"))  # ~12 M samples per cell
    hist: dict[tuple[str, str], list] = defaultdict(list)
    for k, c, run in (valid_runs(raw) if runs is None else runs):
        if layer == "kernel" and (run / "cyclictest-hist.txt").exists():
            h = rtstats.parse_cyclictest_hist(run / "cyclictest-hist.txt")
            if cpu is not None:
                if h.threads <= cpu:
                    continue
                h = rtstats.CyclictestHist(h.bucket_us, [h.counts[cpu]], [h.max_us[cpu]], [h.overflows[cpu]])
            hist[(k, c)].append(h)
        elif layer == "loop" and (run / "ros2-loop.csv").exists():
            for r in csv.DictReader((run / "ros2-loop.csv").open()):
                if r["warmup"] == "0":
                    pooled[(k, c)].append((int(r["wake_ns"]) - int(r["deadline_ns"])) / 1000)
        elif layer == "la" and (run / "logic.vcd").exists():
            params = rtstats.read_params(run / "params.env")
            period, settle = int(params["LOOP_PERIOD_US"]), int(params["SETTLE_S"])
            e = rtstats.vcd_edges_ns(run / "logic.vcd")
            e = [x for x in e if x >= e[0] + settle * 10**9]
            pooled[(k, c)].extend(abs((b - a) / 1000 - period) for a, b in zip(e, e[1:]))
    if layer == "kernel":
        for key, hs in hist.items():
            merged = rtstats.CyclictestHist(hs[0].bucket_us,
                                            [[sum(h.counts[t][i] for h in hs) for i in range(len(hs[0].bucket_us))]
                                             for t in range(hs[0].threads)],
                                            [max(h.max_us[t] for h in hs) for t in range(hs[0].threads)],
                                            [sum(h.overflows[t] for h in hs) for t in range(hs[0].threads)])
            pooled[key] = merged  # type: ignore[assignment]
    if not pooled:
        print(f"skip {name}: no VALID runs with that layer"); return

    xlabel = {"kernel": "cyclictest latency (µs)", "loop": "ROS 2 loop wake latency (µs)",
              "la": "|period − 1 ms| at the GPIO pin (µs)"}[layer]
    fig, axes = plt.subplots(1, len(conditions), figsize=(width or (6.8 if len(conditions) > 1 else 3.8), height),
                             sharey=True, sharex=True, squeeze=False)
    axes = axes[0]
    rows = []
    end_labels: dict = defaultdict(list)   # axis -> its end-of-line labels, de-overlapped below
    for ax, cond in zip(axes, conditions):
        ax.set_title(cond, color=INK, loc="left")
        if not any(pooled.get((key, cond)) for key, *_ in arms):
            ax.text(0.5, 0.5, "no runs yet", transform=ax.transAxes, ha="center", color=MUTED)
        for key, label, color, ls in arms:
            data = pooled.get((key, cond))
            if not data:
                continue
            if layer == "kernel":
                xs, ys = cyclictest_ccdf(data)  # type: ignore[arg-type]
                n = sum(sum(c) for c in data.counts) + sum(data.overflows)  # type: ignore[union-attr]
                worst = max(data.max_us)  # type: ignore[union-attr]
            else:
                xs, ys = ccdf([max(v, 0.01) for v in data])
                n, worst = len(data), max(data)
            (line,) = ax.plot(xs, ys, color=color, ls=ls, label=label)
            # End-of-line label: the label's first word (the campaign labels are one word; the E2
            # labels keep their full text in the legend only, so they cannot run past the panel).
            ann = ax.annotate(label.split(" ")[0], (xs[-1], ys[-1]), xytext=(4, 0),
                              textcoords="offset points", color=INK2, fontsize=7, va="center")
            ann.own_line = line
            end_labels[ax].append(ann)
            rows.append({"condition": cond, "kernel": label, "samples": n, "worst_us": round(worst, 3)})
        ax.set_xscale("log"); ax.set_yscale("log")
        # A tick at every decade in every panel (the default thinned some panels to every other).
        ax.yaxis.set_major_locator(matplotlib.ticker.LogLocator(base=10, numticks=15))
        ax.set_xlabel(xlabel)
    # Headroom on the right so end-of-line direct labels are never clipped.
    lo, hi = axes[0].get_xlim()
    axes[0].set_xlim(lo, hi * 4)
    for anns in end_labels.values():
        separate_labels(fig, anns)
    keep_labels_inside(fig, end_labels)
    check_labels(fig, end_labels, name)
    # The plotted function is P(X >= x); the analyser's x is |period - 1 ms|, not a latency.
    axes[0].set_ylabel({"kernel": "P(latency ≥ x)", "loop": "P(latency ≥ x)",
                        "la": "P(|period − 1 ms| ≥ x)"}[layer])
    handles, labels = axes[0].get_legend_handles_labels() or axes[-1].get_legend_handles_labels()
    if len({r["kernel"] for r in rows}) >= 2:
        one = len(conditions) == 1   # a one-panel figure has room for one legend column only
        fig.legend(handles, labels, loc="upper center", ncol=1 if one else len(arms),
                   bbox_to_anchor=(0.5, 1.16 if one else 1.08))
    save(fig, out, name, rows)


E4_SOURCES = [("campaign-70", "campaign, 70 °C", "o"), ("e2-k612-70", "E2 K612, 70 °C", "^"), ("e4-60", "E4, 60 °C", "s")]
E4_PRIMARY = [("ct_p99.99_us", "cyclictest p99.99 (µs)"), ("ros_wake_us_p99.9", "ROS 2 wake p99.9 (µs)"),
              ("la_absjitter_us_p99.9", "analyser jitter p99.9 (µs)")]


def fig_e4_clock(out: Path, points: Path) -> None:
    """Fig: each primary metric per run against the run's last-120 s median ARM clock (E4 rule,
    descriptive). Colour = kernel (as Figures 1-3), marker = source. Reads e4-clock-points.csv
    (analysis/e4_compare.py). Kernels are offset by -20 / 0 / +20 MHz so their points do not hide
    each other; the CSV keeps the real clock values."""
    if not points.exists():
        print(f"skip e4-clock: {points} not found (run analysis/e4_compare.py first)"); return
    rows = list(csv.DictReader(points.open()))
    offset = {"voluntary": -20.0, "preempt": 0.0, "rt": 20.0}
    fig, axes = plt.subplots(1, 3, figsize=(7.2, 2.6))
    out_rows = []
    for ax, (m, mlabel) in zip(axes, E4_PRIMARY):
        for key, label, color, _ in KERNELS:
            for src, slabel, marker in E4_SOURCES:
                # e4_compare writes the E4 source as "e4-<limit>"; the other two are fixed names.
                want = (lambda s: s.startswith("e4-")) if src == "e4-60" else (lambda s, src=src: s == src)
                sel = [r for r in rows if r["kernel"] == key and want(r["source"]) and r.get(m)]
                if not sel:
                    continue
                xs = [float(r["arm_mhz_last120s_median"]) + offset[key] for r in sel]
                ys = [float(r[m]) for r in sel]
                ax.scatter(xs, ys, s=12, marker=marker, facecolors="none", edgecolors=color, linewidths=0.9,
                           label=f"{label}, {slabel}" if m == E4_PRIMARY[0][0] else None)
                out_rows += [{"metric": m, "kernel": key, "source": r["source"], "run_id": r["run_id"],
                              "arm_mhz_last120s_median": r["arm_mhz_last120s_median"], "value": r[m]} for r in sel]
        ax.set_title(mlabel, color=INK, loc="left")
        ax.xaxis.set_major_formatter(matplotlib.ticker.StrMethodFormatter("{x:,.0f}"))
    fig.supxlabel("ARM clock, last-120 s median (MHz)", fontsize=8, color=INK2, y=-0.04)
    axes[0].set_ylabel("per-run value (µs)")
    # One legend entry per kernel (colour) and per source (marker), kernels on the top row.
    from matplotlib.lines import Line2D
    kh = [Line2D([], [], ls="none", marker="o", mfc="none", mec=c, mew=0.9, ms=4, label=lb)
          for _, lb, c, _ in KERNELS]
    sh = [Line2D([], [], ls="none", marker=mk, mfc="none", mec=INK2, mew=0.9, ms=4, label=sl)
          for _, sl, mk in E4_SOURCES]
    handles = [h for pair in zip(kh, sh) for h in pair]
    fig.legend(handles, [h.get_label() for h in handles], loc="upper center", ncol=3, fontsize=7,
               bbox_to_anchor=(0.5, 1.13))
    save(fig, out, "e4-clock", out_rows)


def fig_e3_variants(raw: Path, out: Path) -> None:
    """Fig: E3 iomix work per CPU second, one dot per run, by variant; bar = median. Left:
    PREEMPT_RT (part 1); right: PREEMPT (part 2). Dashed line: the rules' "effect present" bound,
    (1 - EFFECT_FRAC) x min(other kernels' campaign phase-2 cooled medians), from iomix_check."""
    parts = [(raw / d, t) for d, t in E3_PARTS if (raw / d).is_dir()]
    if not parts:
        print("skip e3-variants: no E3 main blocks"); return
    bound = (1 - iomix_check.EFFECT_FRAC) * min(iomix_check.CAMPAIGN_OTHER_P2_COOLED_MEDIANS)
    fig, axes = plt.subplots(1, len(parts), figsize=(6.8, 2.8), sharey=True, squeeze=False)
    rows = []
    for ax, (root, title) in zip(axes[0], parts):
        runs = iomix_check.load_runs(root)
        ax.set_title(title, color=INK, loc="left")
        for i, (v, _) in enumerate(E3_VARIANTS):
            rs = [r for r in runs if r["variant"] == v]
            ys = [r["iomix_ops_per_cpu_s"] for r in rs]
            if not ys:
                continue
            xs = [i + (j - (len(ys) - 1) / 2) * 0.09 for j in range(len(ys))]
            ax.plot(xs, ys, "o", ms=3.5, color=INK2, mfc="none", mew=0.9)
            med = statistics.median(ys)
            ax.plot([i - 0.28, i + 0.28], [med, med], color=INK, lw=1.8)
            rows += [{"part": title, "variant": v, "run": r["run"], "iomix_ops_per_cpu_s": round(r["iomix_ops_per_cpu_s"], 1),
                      "median": round(med, 1)} for r in rs]
        ax.axhline(bound, color=MUTED, ls="--", lw=0.8)
        # Label at the left end of the line: the C dots sit near the bound on the right (part 1).
        ax.annotate(f"effect-present bound {bound:,.0f}", (-0.45, bound), xytext=(0, 3),
                    textcoords="offset points", ha="left", va="bottom", color=MUTED, fontsize=6.5)
        ax.set_xticks(range(len(E3_VARIANTS)))
        ax.set_xticklabels([lab for _, lab in E3_VARIANTS], rotation=25, ha="right")
        ax.grid(axis="x", visible=False)
        ax.yaxis.set_major_formatter(matplotlib.ticker.StrMethodFormatter("{x:,.0f}"))
    axes[0][0].set_ylabel("iomix bogo-ops per CPU second")
    save(fig, out, "e3-variants", rows)


def fig_thermal_timeline(raw: Path, out: Path) -> None:
    """Fig: SoC temperature and ARM clock over one run per (kernel, condition) - two stacked
    panels sharing time (no dual axis)."""
    picked = {}
    for k, c, run in valid_runs(raw):
        picked.setdefault((k, c), run)  # first VALID run of each cell
    if not picked:
        print("skip thermal-timeline: no VALID runs"); return
    fig, (a1, a2) = plt.subplots(2, 1, figsize=(6.8, 3.6), sharex=True)
    rows = []
    late_temps: dict[str, list[float]] = defaultdict(list)   # condition -> temps late in phase 2
    for (k, c), run in sorted(picked.items()):
        env = rtstats.read_env(run / "manifest.env")
        t0 = int(env["phase1_start_wall_ns"])
        label, color, ls = next((lb, co, l) for key, lb, co, l in KERNELS if key == k)
        w = [r for r in csv.DictReader((run / "watchdog.csv").open()) if r["temp_mC"]]
        ts = [(int(r["t_wall_ns"]) - t0) / 1e9 for r in w]
        temps = [int(r["temp_mC"]) / 1000 for r in w]
        # One legend entry per kernel; the condition is told apart by the curves' shape and a label.
        seen = {h.get_label() for h in a1.get_lines()}
        a1.plot(ts, temps, color=color, ls=ls, label=label if label not in seen else "_nolegend_")
        a2.plot(ts, [int(r["arm_hz"]) / 1e6 for r in w], color=color, ls=ls)
        late_temps[c] += [v for t, v in zip(ts, temps) if 900 <= t <= 1100]
        rows.append({"kernel": label, "condition": c, "run": run.name,
                     "temp_max_C": max(int(r["temp_mC"]) for r in w) / 1000})
    a1.set_ylabel("SoC temperature (°C)"); a2.set_ylabel("ARM clock (MHz)")
    a2.set_xlabel("time since phase 1 start (s)")
    # Absolute clock scale from 0: a throttle step (to ~1.5 GHz) must read as a drop,
    # and readout noise of a few kHz must not.
    a2.set_ylim(0, 2700); a2.yaxis.set_major_formatter(matplotlib.ticker.StrMethodFormatter("{x:,.0f}"))
    phase_s = int(rtstats.read_params(next(iter(picked.values())) / "params.env")["PHASE_DURATION_S"])
    for ax in (a1, a2):
        for x, name in ((0, "phase 1"), (phase_s, "phase 2")):
            ax.axvline(x, color=AXIS, lw=0.8)
    for x, name in ((0, "phase 1"), (phase_s, "phase 2")):
        a2.annotate(name, (x, 0), xytext=(3, 3), textcoords="offset points", color=INK2, fontsize=7)
    a1.axhline(85, color=MUTED, lw=0.8, ls="-.")
    a1.annotate("85 °C abort", (1, 85), xycoords=("axes fraction", "data"), ha="right",
                xytext=(0, 2), textcoords="offset points", color=INK2, fontsize=7)
    # Direct labels for the two groups of curves: throttled runs (fan stopped, pre-heated to the
    # 70 C soft limit) sit above, cooled runs (fan at state 4) below.
    for c, text, va, dy in (("throttled", "throttled (fan stopped)", "bottom", 1.5),
                            ("cooled", "cooled (fan at state 4)", "top", -1.5)):
        if late_temps.get(c):
            y = (max if c == "throttled" else min)(late_temps[c]) + dy
            a1.annotate(text, (1000, y), ha="center", va=va, color=INK2, fontsize=7)
    if len(rows) >= 2:
        hl = dict(zip(*reversed(a1.get_legend_handles_labels())))   # label -> handle
        order = [lb for _, lb, _, _ in KERNELS if lb in hl]          # same order as the other figures
        fig.legend([hl[lb] for lb in order], order, loc="upper center", ncol=3, fontsize=7,
                   bbox_to_anchor=(0.5, 1.02))
    save(fig, out, "thermal-timeline", rows)


PRIMARY = [("ct_p99.99_us", "cyclictest p99.99 (µs)"), ("ros_wake_us_p99.9", "ROS 2 wake p99.9 (µs)"),
           ("la_absjitter_us_p99.9", "analyser jitter p99.9 (µs)")]


def campaign_rows() -> list[dict]:
    """VALID campaign runs from data/derived/runs.csv (derive.py), with kernel, condition and the
    run's start time parsed from its run_id (…-YYYYmmddTHHMMSSZ)."""
    rows = []
    for r in csv.DictReader((REPO / "data" / "derived" / "runs.csv").open(encoding="utf-8")):
        if r["status"] != "VALID" or not r["block"].startswith("campaign-"):
            continue
        parts = r["block"].split("-")
        r["_kernel"], r["_cond"] = parts[1], parts[2]
        r["_t"] = datetime.strptime(r["run_id"].rsplit("-", 1)[1], "%Y%m%dT%H%M%SZ").replace(tzinfo=timezone.utc)
        rows.append(r)
    return rows


def fig_per_run(out: Path) -> None:
    """Fig: per-run values of the three primary metrics, one column per configuration, with the
    median marked - the data behind rule 2 (paper/analysis-rule.md)."""
    rows = campaign_rows()
    if not rows:
        print("skip per-run: no runs.csv rows"); return
    fig, axes = plt.subplots(1, 3, figsize=(6.8, 2.6))
    out_rows = []
    for ax, (m, label) in zip(axes, PRIMARY):
        x, ticks, names = 0.0, [], []
        for key, klabel, color, _ in KERNELS:
            for cond in CONDITIONS:
                vals = sorted(float(r[m]) for r in rows if r["_kernel"] == key and r["_cond"] == cond and r[m])
                if not vals:
                    continue
                ax.scatter([x + (i % 5 - 2) * 0.06 for i in range(len(vals))], vals, s=6, color=color,
                           alpha=0.8 if cond == "cooled" else 0.5, marker="o" if cond == "cooled" else "^",
                           linewidths=0)
                n = len(vals)
                med = vals[n // 2] if n % 2 else (vals[n // 2 - 1] + vals[n // 2]) / 2
                ax.plot([x - 0.25, x + 0.25], [med, med], color=INK, lw=1.2)
                out_rows.append({"metric": m, "kernel": klabel, "condition": cond, "n": n, "median": med})
                # Kernel and condition on two lines, so the rotated 7 pt labels need half the height.
                ticks.append(x); names.append(f"{klabel}\n{cond}")
                x += 1
            x += 0.5
        ax.set_xticks(ticks); ax.set_xticklabels(names, fontsize=7, rotation=90)
        ax.set_title(label, color=INK, loc="left", fontsize=7.5)
    axes[0].set_ylabel("per-run value (µs)")
    fig.tight_layout()
    save(fig, out, "per-run-primary", out_rows)


def fig_drift(out: Path) -> None:
    """Fig: each primary metric against the run's start time (analysis-rule.md, Limits: drift over
    the campaign is checked with a plot of each primary metric against run time)."""
    rows = campaign_rows()
    if not rows:
        print("skip drift: no runs.csv rows"); return
    fig, axes = plt.subplots(3, 1, figsize=(6.8, 5.4), sharex=True)
    t0 = min(r["_t"] for r in rows)
    out_rows = []
    for ax, (m, label) in zip(axes, PRIMARY):
        for key, klabel, color, _ in KERNELS:
            for cond in CONDITIONS:
                pts = sorted(((r["_t"] - t0).total_seconds() / 86400, float(r[m])) for r in rows
                             if r["_kernel"] == key and r["_cond"] == cond and r[m])
                if pts:
                    ax.scatter([p[0] for p in pts], [p[1] for p in pts], s=7, color=color,
                               marker="o" if cond == "cooled" else "^", linewidths=0,
                               label=f"{klabel} · {cond}" if ax is axes[0] else None)
                    out_rows += [{"metric": m, "kernel": klabel, "condition": cond, "day": round(d, 4), "value": v}
                                 for d, v in pts]
        ax.set_ylabel(label, fontsize=7)
    axes[-1].set_xlabel(f"days since first campaign run ({t0:%Y-%m-%d %H:%M} UTC)")
    axes[0].legend(fontsize=6, ncol=3, loc="lower center", bbox_to_anchor=(0.5, 1.02))
    save(fig, out, "drift-primary", out_rows)


def fig_energy(out: Path) -> None:
    """Fig: RQ2 energy under deviation D4 (paper/energy-rule.md). (a) PMIC rail power per counted run
    against its round; (b) the per-round paired differences of each kernel pair, with their median,
    the seeded bootstrap 95 % CI of the median (as analysis/energy.py) and the +/-3 % SDI band."""
    import random
    import statistics
    import baseline
    src = REPO / "data" / "derived" / "energy-4-energy-runs.csv"
    if not src.exists():
        print("skip energy: no energy-4-energy-runs.csv"); return
    rows = [r for r in csv.DictReader(src.open()) if r.get("counted") == "True" and r.get("pmic_W_mean")]
    if not rows:
        print("skip energy: no counted rows"); return
    by_round: dict[int, dict[str, float]] = defaultdict(dict)
    for r in rows:
        by_round[int(r["round"])][r["model"]] = float(r["pmic_W_mean"])
    rounds = sorted(rd for rd, ks in by_round.items() if all(k in ks for k, *_ in KERNELS))
    allv = [v for rd in rounds for v in by_round[rd].values()]
    sdi = 0.03 * statistics.median(allv)
    fig, (a1, a2) = plt.subplots(1, 2, figsize=(6.8, 2.6), gridspec_kw={"width_ratios": [1.25, 1]})
    out_rows = []
    for i, (key, klabel, color, ls) in enumerate(KERNELS):
        ys = [by_round[rd][key] for rd in rounds]
        a1.plot([rd + (i - 1) * 0.12 for rd in rounds], ys, ls=ls, marker="o", ms=3, color=color, lw=1.0, label=klabel)
        out_rows += [{"panel": "a", "kernel": klabel, "round": rd, "pmic_W_mean": y} for rd, y in zip(rounds, ys)]
    a1.set_xlabel("round"); a1.set_ylabel("PMIC rail power (W)", fontsize=7)
    a1.set_xticks(rounds)
    a1.legend(fontsize=7, ncol=1, loc="lower left")
    a1.set_title("(a) per run", color=INK, loc="left", fontsize=7.5)
    pairs = [("voluntary", "preempt"), ("voluntary", "rt"), ("preempt", "rt")]
    names = {k: lbl for k, lbl, *_ in KERNELS}
    a2.axhspan(-sdi, sdi, color=GRID, alpha=0.6, lw=0, label=f"±3 % threshold (±{sdi:.3f} W)")
    a2.axhline(0, color=AXIS, lw=0.8)
    for x, (a, b) in enumerate(pairs):
        d = sorted(by_round[rd][a] - by_round[rd][b] for rd in rounds)
        lo, hi = baseline.boot_median_ci(d, random.Random(baseline.BOOT_SEED))
        med = statistics.median(d)
        a2.scatter([x + (j % 5 - 2) * 0.05 for j in range(len(d))], d, s=7, color=MUTED, linewidths=0)
        a2.plot([x - 0.22, x + 0.22], [med, med], color=INK, lw=1.3)
        a2.plot([x, x], [lo, hi], color=INK, lw=2.4, solid_capstyle="butt")
        out_rows.append({"panel": "b", "pair": f"{names[a]} - {names[b]}", "n": len(d), "median_W": med,
                         "ci_lo_W": lo, "ci_hi_W": hi, "sdi_W": sdi})
    a2.set_xticks(range(len(pairs)))
    a2.set_xticklabels([f"{names[a]}\n− {names[b]}" for a, b in pairs], fontsize=7)
    a2.set_ylim(-1.6 * sdi, 1.6 * sdi)
    a2.set_ylabel("paired difference per round (W)", fontsize=7)
    a2.set_title("(b) paired differences", color=INK, loc="left", fontsize=7.5)
    a2.legend(fontsize=7, loc="upper right")
    fig.tight_layout()
    cols = list(dict.fromkeys(k for r in out_rows for k in r))
    save(fig, out, "energy-pmic", [{c: r.get(c, "") for c in cols} for r in out_rows])


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--raw", type=Path, default=REPO / "data" / "raw")
    ap.add_argument("--out", type=Path, default=None,
                    help="output folder (default paper/figures, or paper/figures-ieee with --style ieee)")
    ap.add_argument("--only", default="campaign,e2,e3,e4,e5a",
                    help="comma list of figure groups: campaign (the original six), e2, e3, e4, e5a")
    ap.add_argument("--e4-points", type=Path, default=REPO / "data" / "derived" / "e4-clock-points.csv")
    ap.add_argument("--style", choices=["paper", "ieee"], default="paper",
                    help="ieee: fonts and background for the IEEE Access version (IEEE_STYLE)")
    a = ap.parse_args()
    if a.style == "ieee":
        plt.rcParams.update(IEEE_STYLE)
    if a.out is None:
        a.out = REPO / "paper" / ("figures-ieee" if a.style == "ieee" else "figures")
    only = set(a.only.split(","))
    if "campaign" in only:
        for layer in ("kernel", "loop", "la"):
            fig_tail_ccdf(a.raw, a.out, layer)
        fig_thermal_timeline(a.raw, a.out)
        fig_per_run(a.out)
        fig_drift(a.out)
        fig_energy(a.out)
    if "e2" in only:
        for layer in ("kernel", "loop", "la"):
            # IEEE: drawn near the width at which the stacked panels print, so their text is not
            # shrunk below the template's sizes.
            fig_tail_ccdf(a.raw, a.out, layer, runs=e2_runs(a.raw), arms=E2_ARMS, name=f"e2-tail-{layer}",
                          **({"width": 5.4, "height": 2.0} if a.style == "ieee" else {}))
    if "e3" in only:
        fig_e3_variants(a.raw, a.out)
    if "e4" in only:
        fig_e4_clock(a.out, a.e4_points)
    if "e5a" in only:
        for layer in ("kernel", "loop", "la"):
            fig_tail_ccdf(a.raw, a.out, layer, runs=e5a_runs(a.raw), arms=E5A_ARMS, name=f"e5a-tail-{layer}",
                          conditions=["cooled"], width=3.5 if a.style == "ieee" else None)
        fig_tail_ccdf(a.raw, a.out, "kernel", runs=e5a_runs(a.raw), arms=E5A_ARMS, name="e5a-tail-kernel-cpu3",
                      conditions=["cooled"], cpu=3, width=3.5 if a.style == "ieee" else None)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
