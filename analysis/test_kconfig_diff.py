#!/usr/bin/env python3
"""Synthetic test of analysis/kconfig_diff.py (no files written). python3 analysis/test_kconfig_diff.py"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import kconfig_diff as kd  # noqa: E402

FAILS = 0


def check(name, ok):
    global FAILS
    print(("ok   " if ok else "FAIL ") + name); FAILS += not ok


REF = """CONFIG_HZ_250=y
CONFIG_HZ=250
CONFIG_PREEMPT_RT=y
# CONFIG_NO_HZ_FULL is not set
CONFIG_SCHED_MC=y
CONFIG_NUMA=y
CONFIG_FTRACE_SYSCALLS=y
CONFIG_RCU_EXPERT=y
CONFIG_NET=y
CONFIG_IRQ_TIME_ACCOUNTING=y
""".splitlines()

# Same timing keys; wide area: FTRACE_SYSCALLS gone, NUMA_EMULATION new, RCU_EXPERT changed;
# NET differs but is outside the areas; a commented-out key never counts.
NEW = """CONFIG_HZ=250
CONFIG_HZ_250=y
CONFIG_PREEMPT_RT=y
# CONFIG_SCHED_SMT is not set
CONFIG_SCHED_MC=y
CONFIG_NUMA=y
CONFIG_NUMA_EMULATION=y
CONFIG_RCU_EXPERT=m
CONFIG_NET=m
CONFIG_IRQ_TIME_ACCOUNTING=y
""".splitlines()

a, b, nd = kd.narrow(REF, NEW)
check("narrow: 5 keys each, order ignored", len(a) == 5 and len(b) == 5)
check("narrow: identical", nd == [])
check("narrow: commented-out options not matched", not any(l.startswith("#") for l in a + b))
check("narrow: NUMA_EMULATION not a KEYS option", "CONFIG_NUMA_EMULATION=y" not in b)

_, _, nd2 = kd.narrow(REF, [l.replace("CONFIG_HZ=250", "CONFIG_HZ=1000") for l in NEW])
check("narrow: HZ change found", nd2 == ["< CONFIG_HZ=250", "> CONFIG_HZ=1000"])

sa, sb = kd.set_options(REF), kd.set_options(NEW)
w = kd.wide(sa, sb)
check("wide: expected lines", w == ["< CONFIG_FTRACE_SYSCALLS=y", "> CONFIG_NUMA_EMULATION=y",
                                    "< CONFIG_RCU_EXPERT=y", "> CONFIG_RCU_EXPERT=m"])
check("wide: 3 options", kd.option_names(w) == ["CONFIG_FTRACE_SYSCALLS", "CONFIG_NUMA_EMULATION",
                                                "CONFIG_RCU_EXPERT"])
check("all differing: NET counted outside the areas", len(kd.differing(sa, sb)) == 4)

old = "matched keys: 6.12 5, 6.6 5\n--- wider\n< CONFIG_FTRACE_SYSCALLS=y\n> CONFIG_NUMA_EMULATION=y\n(wider diff lines: 2)\n"
md, c = kd.report(REF, NEW, old)
check("report: counts", (c["narrow_ref"], c["narrow_diff"], c["wide_options"], c["wide_both_set"])
      == (5, 0, 3, 1))
check("report: mismatch with old file found", c["mine_not_old"] == 2 and c["old_not_mine"] == 0
      and "here only: < CONFIG_RCU_EXPERT=y" in md)
md2, c2 = kd.report(REF, NEW, "\n".join(w))
check("report: same lines as old file", c2["mine_not_old"] == 0 and "same set of lines" in md2)

check("KEYS matches kernel/build-e2.sh", kd.check_keys(kd.BUILD.read_text(encoding="utf-8")) is None)
try:
    kd.check_keys("KEYS='^CONFIG_(HZ)='\n")
    check("KEYS drift stops the script", False)
except SystemExit:
    check("KEYS drift stops the script", True)

print("PASS" if not FAILS else f"{FAILS} FAILED")
sys.exit(1 if FAILS else 0)
