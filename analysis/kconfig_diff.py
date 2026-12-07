#!/usr/bin/env python3
"""E2 configuration comparison (paper/e2-patch-rule.md, confounds): the K66 build's .config
against the K612 (6.12 RT) config, from the two committed files. Standard library only.

    python3 analysis/kconfig_diff.py

1. Narrow: the timing-relevant options chosen by the KEYS regex in kernel/build-e2.sh (copied
   below and checked against that file), compared as build-e2.sh did:
   diff <(grep -E "$KEYS" ref | sort) <(grep -E "$KEYS" new | sort).
2. Wide: every set option (CONFIG_X=value) whose name matches AREAS, outside the narrow keys, that
   is set in only one config or set to different values. The script that made
   kernel/e2/config-diff-wide.txt is not in the repository; AREAS is a reconstruction, and the
   result is compared with that file line by line.

Reads only kernel/rt/v2/, kernel/e2/ and kernel/build-e2.sh. Writes data/derived/e2-config-diff.md.
"""
from __future__ import annotations

import re
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
REF = REPO / "kernel/rt/v2/config-6.12.105-rt-v2+"
NEW = REPO / "kernel/e2/config-6.6.78-rt51-e2+"
BUILD = REPO / "kernel/build-e2.sh"
OLD_WIDE = REPO / "kernel/e2/config-diff-wide.txt"
OUT = REPO / "data/derived/e2-config-diff.md"

# Exact copy of KEYS in kernel/build-e2.sh (line 68); check_keys() fails if they drift apart.
KEYS = (r"^CONFIG_(HZ|HZ_[0-9]+|NO_HZ[A-Z_]*|HIGH_RES_TIMERS|PREEMPT[A-Z_]*|RCU_BOOST[A-Z_]*|"
        r"IRQ_FORCED_THREADING|CPU_FREQ_DEFAULT_GOV_[A-Z]+|CPU_IDLE|ARM_PSCI_CPUIDLE|SCHED_[A-Z_]*|NUMA)=")
# Wide areas, searched anywhere in the option name: scheduling, timers, RCU, cpufreq, cpuidle,
# irq (as named in config-diff-wide.txt's header), plus NUMA and tracing, which that file's list
# also contains.
AREAS = r"SCHED|HZ|TIMER|TICK|RCU|CPU_?FREQ|CPU_?IDLE|IRQ|PREEMPT|NUMA|TRACE"
SET = re.compile(r"^(CONFIG_[A-Za-z0-9_]+)=(.*)$")


def check_keys(build_text: str) -> None:
    m = re.search(r"^KEYS='([^']*)'", build_text, re.M)
    if not m or m.group(1) != KEYS:
        sys.exit(f"KEYS in this script differs from {BUILD.relative_to(REPO)}; stop")


def narrow(ref_lines: list[str], new_lines: list[str]) -> tuple[list[str], list[str], list[str]]:
    """grep -E KEYS on each config, sorted; returns (ref matches, new matches, diff lines)."""
    k = re.compile(KEYS)
    a = sorted(l for l in ref_lines if k.search(l))
    b = sorted(l for l in new_lines if k.search(l))
    only_a = [l for l in a if l not in b]
    only_b = [l for l in b if l not in a]
    return a, b, [f"< {l}" for l in only_a] + [f"> {l}" for l in only_b]


def set_options(lines: list[str]) -> dict[str, str]:
    out = {}
    for l in lines:
        m = SET.match(l)
        if m:
            out[m.group(1)] = m.group(2)
    return out


def differing(a: dict[str, str], b: dict[str, str]) -> list[str]:
    return sorted(k for k in a.keys() | b.keys() if a.get(k) != b.get(k))


def wide(a: dict[str, str], b: dict[str, str]) -> list[str]:
    """Diff lines (< ref, > new) for set options in AREAS, outside KEYS, that differ."""
    k, r = re.compile(KEYS), re.compile(AREAS)
    out = []
    for name in differing(a, b):
        if r.search(name[len("CONFIG_"):]) and not k.search(f"{name}="):
            if name in a:
                out.append(f"< {name}={a[name]}")
            if name in b:
                out.append(f"> {name}={b[name]}")
    return out


def option_names(diff_lines: list[str]) -> list[str]:
    return sorted({l[2:].split("=", 1)[0] for l in diff_lines})


def old_wide_lines(text: str) -> list[str]:
    return [l.strip() for l in text.splitlines() if l.startswith(("< ", "> "))]


def report(ref_lines, new_lines, old_wide_text) -> tuple[str, dict]:
    a_k, b_k, nd = narrow(ref_lines, new_lines)
    a, b = set_options(ref_lines), set_options(new_lines)
    wd = wide(a, b)
    old = old_wide_lines(old_wide_text)
    only_mine, only_old = sorted(set(wd) - set(old)), sorted(set(old) - set(wd))
    both_set = [n for n in option_names(wd) if n in a and n in b]
    c = {"narrow_ref": len(a_k), "narrow_new": len(b_k), "narrow_diff": len(nd),
         "set_ref": len(a), "set_new": len(b), "all_diff": len(differing(a, b)),
         "wide_lines": len(wd), "wide_options": len(option_names(wd)),
         "wide_only_ref": sum(l.startswith("<") for l in wd),
         "wide_only_new": sum(l.startswith(">") for l in wd),
         "wide_both_set": len(both_set), "old_lines": len(old),
         "mine_not_old": len(only_mine), "old_not_mine": len(only_old)}
    fence = "```"
    md = [
        "# E2 configuration comparison: K66 against K612",
        "",
        "Made by `analysis/kconfig_diff.py` from the two committed configs. Do not edit by hand.",
        "",
        f"- K612: `{REF.relative_to(REPO).as_posix()}`",
        f"- K66: `{NEW.relative_to(REPO).as_posix()}`",
        "",
        "## 1. Timing-relevant options (the KEYS regex of `kernel/build-e2.sh`)",
        "",
        f"{fence}\n{KEYS}\n{fence}",
        "",
        f"- Options matched: K612 {c['narrow_ref']}, K66 {c['narrow_new']}.",
        f"- Differing lines: {c['narrow_diff']}. "
        + ("The two sets are identical." if not nd else "They differ:"),
    ]
    if nd:
        md += ["", fence, *nd, fence]
    md += ["", "Matched options (identical in both):" if not nd else "Matched options, K612:",
           "", fence, *a_k, fence, "",
           "## 2. Wider comparison",
           "",
           "Set options (`CONFIG_X=value`) whose name contains one of these terms, outside the "
           "KEYS options, that are set in only one config or set to different values:",
           "", f"{fence}\n{AREAS}\n{fence}", "",
           f"- Differing options: {c['wide_options']} ({c['wide_lines']} lines). "
           f"Set only in K612: {c['wide_only_ref']}. Set only in K66: {c['wide_only_new']}. "
           f"Set in both with different values: {c['wide_both_set']}.",
           "", "`<` is K612 (6.12), `>` is K66 (6.6).", "", fence, *wd, fence, "",
           "## 3. Check against `kernel/e2/config-diff-wide.txt`",
           "",
           "That file was committed with the E2 build (26a0aed). The script that made it is not "
           "in the repository, so its area regex is not known; the regex above is a "
           "reconstruction.",
           "",
           f"- Lines in the file: {c['old_lines']}. Lines here: {c['wide_lines']}.",
           f"- Here but not in the file: {c['mine_not_old']}. In the file but not here: "
           f"{c['old_not_mine']}."]
    if only_mine or only_old:
        md += ["", fence, *(f"here only: {l}" for l in only_mine),
               *(f"file only: {l}" for l in only_old), fence]
    else:
        md += ["- The two lists are the same set of lines."]
    md += ["", "## 4. Context", "",
           f"- Set options in total: K612 {c['set_ref']}, K66 {c['set_new']}.",
           f"- Set options that differ in any area (set in one only, or different values): "
           f"{c['all_diff']}.", ""]
    return "\n".join(md), c


def main() -> None:
    check_keys(BUILD.read_text(encoding="utf-8"))
    ref_lines = REF.read_text(encoding="utf-8").splitlines()
    new_lines = NEW.read_text(encoding="utf-8").splitlines()
    md, c = report(ref_lines, new_lines, OLD_WIDE.read_text(encoding="utf-8"))
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(md, encoding="utf-8", newline="\n")
    for k, v in c.items():
        print(f"{k}: {v}")
    print(f"wrote {OUT.relative_to(REPO).as_posix()}")


if __name__ == "__main__":
    main()
