# E2 configuration comparison: K66 against K612

Made by `analysis/kconfig_diff.py` from the two committed configs. Do not edit by hand.

- K612: `kernel/rt/v2/config-6.12.105-rt-v2+`
- K66: `kernel/e2/config-6.6.78-rt51-e2+`

## 1. Timing-relevant options (the KEYS regex of `kernel/build-e2.sh`)

```
^CONFIG_(HZ|HZ_[0-9]+|NO_HZ[A-Z_]*|HIGH_RES_TIMERS|PREEMPT[A-Z_]*|RCU_BOOST[A-Z_]*|IRQ_FORCED_THREADING|CPU_FREQ_DEFAULT_GOV_[A-Z]+|CPU_IDLE|ARM_PSCI_CPUIDLE|SCHED_[A-Z_]*|NUMA)=
```

- Options matched: K612 23, K66 23.
- Differing lines: 0. The two sets are identical.

Matched options (identical in both):

```
CONFIG_CPU_FREQ_DEFAULT_GOV_ONDEMAND=y
CONFIG_CPU_IDLE=y
CONFIG_HIGH_RES_TIMERS=y
CONFIG_HZ=250
CONFIG_HZ_250=y
CONFIG_IRQ_FORCED_THREADING=y
CONFIG_NO_HZ=y
CONFIG_NO_HZ_COMMON=y
CONFIG_NO_HZ_IDLE=y
CONFIG_NUMA=y
CONFIG_PREEMPTION=y
CONFIG_PREEMPT_COUNT=y
CONFIG_PREEMPT_NOTIFIERS=y
CONFIG_PREEMPT_RCU=y
CONFIG_PREEMPT_RT=y
CONFIG_RCU_BOOST=y
CONFIG_RCU_BOOST_DELAY=500
CONFIG_SCHED_AUTOGROUP=y
CONFIG_SCHED_DEBUG=y
CONFIG_SCHED_HRTICK=y
CONFIG_SCHED_INFO=y
CONFIG_SCHED_MM_CID=y
CONFIG_SCHED_TRACER=y
```

## 2. Wider comparison

Set options (`CONFIG_X=value`) whose name contains one of these terms, outside the KEYS options, that are set in only one config or set to different values:

```
SCHED|HZ|TIMER|TICK|RCU|CPU_?FREQ|CPU_?IDLE|IRQ|PREEMPT|NUMA|TRACE
```

- Differing options: 11 (11 lines). Set only in K612: 8. Set only in K66: 3. Set in both with different values: 0.

`<` is K612 (6.12), `>` is K66 (6.6).

```
< CONFIG_FTRACE_SYSCALLS=y
> CONFIG_GENERIC_ARCH_NUMA_EMULATION=y
< CONFIG_GENERIC_IRQ_KEXEC_CLEAR_VM_FORWARD=y
< CONFIG_GROUP_SCHED_WEIGHT=y
> CONFIG_HAVE_KVM_IRQFD=y
< CONFIG_IRQ_MSI_LIB=y
< CONFIG_NEED_TASKS_RCU=y
< CONFIG_NUMA_EMU=y
> CONFIG_NUMA_EMULATION=y
< CONFIG_NUMA_MEMBLKS=y
< CONFIG_USER_STACKTRACE_SUPPORT=y
```

## 3. Check against `kernel/e2/config-diff-wide.txt`

That file was committed with the E2 build (26a0aed). The script that made it is not in the repository, so its area regex is not known; the regex above is a reconstruction.

- Lines in the file: 11. Lines here: 11.
- Here but not in the file: 0. In the file but not here: 0.
- The two lists are the same set of lines.

## 4. Context

- Set options in total: K612 3936, K66 3804.
- Set options that differ in any area (set in one only, or different values): 259.
