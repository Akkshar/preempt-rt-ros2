#!/usr/bin/env python3
"""Regeneration check: rerun every command that writes data/derived/ and compare with a reference.

    python3 release/regen_check.py --tree <dir> --reference <dir> [--report <file.md>]
        [--figures-out <dir>] [--figures-reference <dir>] [--skip-figures] [--skip-tests]

<tree> is a full repository tree with the raw data unpacked in data/raw/. <reference> holds
data/derived/ as committed (release/export.py writes it to reference/data/derived/). The tree's
data/derived/ is emptied first (except .gitkeep), so every compared file is written by this run.

A file passes if it is byte-identical to the reference, or identical once CRLF line ends are
turned into LF: git stores data/derived/ with LF (`* text=auto` in .gitattributes), while the
csv module writes CRLF. Any other difference fails, and the first differing lines are logged.
The test suites run afterwards; figures.py runs last and its CSV outputs (the plotted values) are
compared with --figures-reference if given. Exit 0 only if everything passes.
"""
from __future__ import annotations

import argparse
import difflib
import os
import platform
import shlex
import shutil
import subprocess
import sys
import time
from datetime import datetime, timezone
from pathlib import Path

CAMPAIGN = [f"campaign-{k}-{c}-{ab}" for k in ("preempt", "rt", "voluntary")
            for c in ("cooled", "throttled") for ab in ("a", "b")]

# Every command that writes data/derived/, in dependency order. The block lists and their order
# are the ones in the committed files (derive.py writes rows in argument order).
COMMANDS: list[list[str]] = [
    ["analysis/derive.py", "baseline-rt-cooled-1", *CAMPAIGN],                       # runs.csv
    ["analysis/derive.py", "--out", "data/derived/runs-e2.csv", "baseline-rt-cooled-1",
     *[f"e2-k612-cooled-{i}" for i in range(1, 5)], *[f"e2-k66-cooled-{i}" for i in range(1, 5)],
     "e2-k612-throttled-1", "e2-k612-throttled-2", "e2-k66-throttled-1", "e2-k66-throttled-2"],
    ["analysis/derive.py", "--out", "data/derived/runs-e4.csv", "baseline-rt-cooled-1",
     *[f"campaign-{k}-{c}-{ab}" for k in ("voluntary", "preempt", "rt")
       for c in ("cooled", "throttled") for ab in ("a", "b")],
     "e2-k612-throttled-1", "e2-k612-throttled-2",
     *[f"e4-60-{k}-{i}" for k in ("rt", "preempt", "voluntary") for i in (1, 2)]],
    ["analysis/derive.py", "--out", "data/derived/runs-e5a.csv", "baseline-rt-cooled-1",
     "campaign-rt-cooled-a", "campaign-rt-cooled-b", *[f"e2-k612-cooled-{i}" for i in range(1, 5)],
     "e5a-a-1", "e5a-b-1", "e5a-b-2", "e5a-a-2"],
    ["analysis/fan_levels.py"],
    ["analysis/baseline.py", "baseline-rt-cooled-1"],
    ["analysis/gate.py", "baseline-rt-cooled-1"],
    ["analysis/compare.py"],
    ["analysis/campaign_uv_check.py"],
    ["analysis/stress_breakdown.py"],
    ["analysis/kconfig_diff.py"],
    ["analysis/e2_compare.py", "--runs", "data/derived/runs-e2.csv"],
    ["analysis/stress_breakdown.py", "--set", "e2"],
    ["analysis/iomix_check.py", "data/raw/iomix-check-20261119T1357"],
    ["analysis/iomix_check.py", "data/raw/iomix-check2-20261123T2118", "--rule2"],
    ["analysis/iomix_check.py", "data/raw/e3-pilot-20261125T1845", "--rule3", "--gate"],
    ["analysis/iomix_check.py", "data/raw/e3-pilot2-20261125T1919", "--rule3", "--gate"],
    ["analysis/iomix_check.py", "data/raw/e3-main-20261125T1946", "--rule3", "--method", "subnet"],
    ["analysis/iomix_check.py", "data/raw/e3-part2-20261126T0634", "--rule3", "--method", "subnet",
     "--kernel", "preempt", "--part1", "data/raw/e3-main-20261125T1946"],
    ["harness/e4_sequence.py", "gate"],
    ["analysis/e4_compare.py", "--runs", "data/derived/runs-e4.csv"],
    ["harness/e5a_sequence.py", "gate"],
    ["analysis/e5a_compare.py"],
    ["analysis/energy.py", "pilot", "pilot-energy-1"],
    ["analysis/energy.py", "pilot", "pilot-energy-2"],
    ["analysis/energy.py", "pilot", "pilot-energy-3"],
    ["analysis/energy.py", "pilot", "pilot-energy-pmic-1", "--source", "pmic"],
    ["analysis/energy.py", "block", "--glob", "energy-4-r*", "--source", "pmic"],
    ["analysis/energy4_descriptives.py"],
    ["analysis/x86_compare.py", "data/raw/x86-e1-2026-11-29/x86-sequence-20261129T153840/runs"],
    ["analysis/stress_breakdown.py", "--set", "x86"],
    ["analysis/x86_run_summary.py",
     "data/raw/x86-final-2026-11-22/final-check-20261122T022512/check-x86-20261122T022155",
     "data/derived/x86-check-20261122T022155-summary.md"],
    ["analysis/x86_run_summary.py",
     "data/raw/x86-setup-2026-11-22/dryrun-now-x86-20261121T201318/dryrun-now-x86-20261121T201318",
     "data/derived/x86-dryrun-now-20261121T201318-summary.md"],
]


def command_lines() -> list[str]:
    return ["python3 " + " ".join(shlex.quote(x) for x in c) for c in COMMANDS]


def compare(new: bytes, ref: bytes) -> str:
    if new == ref:
        return "identical"
    if new.replace(b"\r\n", b"\n") == ref.replace(b"\r\n", b"\n"):
        return "identical (LF)"
    return "DIFFERS"


def first_diff(new: bytes, ref: bytes, n: int = 12) -> list[str]:
    a = ref.replace(b"\r\n", b"\n").decode("utf-8", "replace").splitlines()
    b = new.replace(b"\r\n", b"\n").decode("utf-8", "replace").splitlines()
    return list(difflib.unified_diff(a, b, "reference", "regenerated", n=0, lineterm=""))[:n]


def run(cmd: list[str], cwd: Path, log: Path) -> tuple[int, float]:
    t = time.monotonic()
    with log.open("wb") as f:
        rc = subprocess.run(cmd, cwd=cwd, stdout=f, stderr=subprocess.STDOUT).returncode
    return rc, time.monotonic() - t


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--tree", type=Path, required=True)
    ap.add_argument("--reference", type=Path, required=True, help="dir holding data/derived/ as committed")
    ap.add_argument("--report", type=Path, help="write the Markdown report here")
    ap.add_argument("--logs", type=Path, help="per-command logs (default: <tree>/../regen-logs)")
    ap.add_argument("--figures-out", type=Path, help="figures.py output folder (default: <tree>/../regen-figures)")
    ap.add_argument("--figures-reference", type=Path, help="folder with figure CSVs to compare against")
    ap.add_argument("--skip-figures", action="store_true")
    ap.add_argument("--skip-tests", action="store_true")
    a = ap.parse_args(argv)
    tree = a.tree.resolve()
    refdir = a.reference.resolve() / "data" / "derived"
    logs = (a.logs or tree.parent / "regen-logs").resolve()
    figs = (a.figures_out or tree.parent / "regen-figures").resolve()
    derived = tree / "data" / "derived"
    if not (tree / "data" / "raw").is_dir() or not (tree / "analysis").is_dir() or not refdir.is_dir():
        sys.exit("need <tree>/data/raw, <tree>/analysis and <reference>/data/derived")
    logs.mkdir(parents=True, exist_ok=True)
    py = sys.executable
    started = datetime.now(timezone.utc)

    removed = 0
    for p in derived.iterdir():
        if p.is_file() and p.name != ".gitkeep":
            p.unlink()
            removed += 1
    print(f"emptied {derived} ({removed} files)", flush=True)

    cmd_rows = []
    for i, c in enumerate(COMMANDS, 1):
        print(f"[{i}/{len(COMMANDS)}] {' '.join(c)}", flush=True)
        rc, secs = run([py, *c], tree, logs / f"cmd-{i:02d}.log")
        print(f"    exit {rc}, {secs:.0f} s", flush=True)
        cmd_rows.append((i, c, rc, secs))

    results, diffs = [], {}
    for ref in sorted(refdir.iterdir()):
        if not ref.is_file() or ref.name == ".gitkeep":
            continue
        new = derived / ref.name
        if not new.exists():
            results.append((ref.name, "MISSING"))
            continue
        st = compare(new.read_bytes(), ref.read_bytes())
        results.append((ref.name, st))
        if st == "DIFFERS":
            diffs[ref.name] = first_diff(new.read_bytes(), ref.read_bytes())
    extra = sorted(p.name for p in derived.iterdir()
                   if p.is_file() and p.name != ".gitkeep" and not (refdir / p.name).exists())
    derived_ok = all(st.startswith("identical") for _, st in results) and not extra

    test_rows = []
    if not a.skip_tests:
        tests = sorted((tree / "analysis").glob("test_*.py")) + sorted((tree / "harness" / "tests").glob("test_*.py"))
        tests += sorted((tree / "harness" / "tests").glob("test-*.sh"))
        for t in tests:
            rel = t.relative_to(tree).as_posix()
            print(f"test {rel}", flush=True)
            cmd = ["bash", rel] if t.suffix == ".sh" else [py, rel]
            log = logs / f"test-{t.stem}.log"
            rc, secs = run(cmd, tree, log)
            tail = log.read_text("utf-8", "replace").strip().splitlines()[-1:] or [""]
            test_rows.append((rel, rc, secs, tail[0][:100]))
            print(f"    exit {rc}", flush=True)
    tests_ok = all(rc == 0 for _, rc, _, _ in test_rows)

    fig_rows, fig_rc, fig_secs = [], None, 0.0
    if not a.skip_figures:
        if figs.exists():
            shutil.rmtree(figs)
        print("figures.py", flush=True)
        fig_rc, fig_secs = run([py, "analysis/figures.py", "--out", str(figs)], tree, logs / "figures.log")
        print(f"    exit {fig_rc}, {fig_secs:.0f} s", flush=True)
        if a.figures_reference:
            for ref in sorted(a.figures_reference.glob("*.csv")):
                new = figs / ref.name
                fig_rows.append((ref.name, compare(new.read_bytes(), ref.read_bytes()) if new.exists() else "MISSING"))
    figs_ok = a.skip_figures or (fig_rc == 0 and all(s.startswith("identical") for _, s in fig_rows))

    ok = derived_ok and tests_ok and figs_ok
    try:
        import matplotlib
        mpl = matplotlib.__version__
    except ImportError:
        mpl = "not installed"
    n_id = sum(st == "identical" for _, st in results)
    n_lf = sum(st == "identical (LF)" for _, st in results)
    L = ["# Regeneration check", "",
         "Every command that writes `data/derived/` was run again on the redacted raw data of this",
         "release, in a tree whose `data/derived/` had been emptied first. Each output was compared with",
         "the private repository's committed `data/derived/` (written by `release/regen_check.py`).", "",
         f"- Date (UTC): {started:%Y-%m-%d %H:%M}",
         f"- Platform: {platform.system()} {platform.release()} ({platform.machine()}), Python "
         f"{platform.python_version()}, matplotlib {mpl}",
         f"- Result: **{'PASS' if ok else 'FAIL'}**. data/derived: {len(results)} files compared, "
         f"{n_id} byte-identical, {n_lf} identical after CRLF -> LF (as git stores them), "
         f"{len(results) - n_id - n_lf} different or missing; {len(extra)} unexpected extra files.",
         "", "## Commands", "",
         "Exit codes other than 0 are the scripts' own verdict codes (for example a pilot gate that",
         "failed, as recorded in its output); the comparison below is the check.", "",
         "| # | command | exit | seconds |", "|---|---|---|---|"]
    L += [f"| {i} | `{' '.join(c)}` | {rc} | {s:.0f} |" for i, c, rc, s in cmd_rows]
    L += ["", f"Total: {sum(s for *_, s in cmd_rows) / 60:.1f} min.", "", "## data/derived", "",
          "| file | result |", "|---|---|"]
    L += [f"| `{n}` | {st} |" for n, st in results]
    if extra:
        L += ["", "Extra files written that the reference does not have: " + ", ".join(f"`{e}`" for e in extra)]
    for n, d in diffs.items():
        L += ["", f"First differences in `{n}`:", "", "```diff", *d, "```"]
    if test_rows:
        L += ["", "## Tests", "", "| test | exit | last line |", "|---|---|---|"]
        L += [f"| `{t}` | {rc} | {tail.replace('|', '/')} |" for t, rc, _, tail in test_rows]
    if not a.skip_figures:
        L += ["", "## Figures", "", f"`analysis/figures.py` exit {fig_rc}, {fig_secs:.0f} s."]
        if fig_rows:
            L += ["Plotted values (each figure's CSV) compared with the figures built from the private",
                  "repository:", "", "| CSV | result |", "|---|---|"]
            L += [f"| `{n}` | {st} |" for n, st in fig_rows]
    text = "\n".join(L) + "\n"
    (logs / "regeneration-check.md").write_text(text, encoding="utf-8")
    if a.report:
        a.report.parent.mkdir(parents=True, exist_ok=True)
        a.report.write_text(text, encoding="utf-8")
    print(text)
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
