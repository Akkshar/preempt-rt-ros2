# x86 replication analysis rule

Status: **AGREED 2026-11-22** (user in chat, "Agree with amendments"). Proposed 2026-11-02. It was
agreed before any x86 study data existed: the only x86 run so far is the functional dry run, which
was not a study run (60 s phases, a user logged in, turbo on). It is not changed after the study
data has been seen, and any later change is reported as a deviation. Design and setup:
`paper/x86-replication-plan.md`; harness: `harness/x86/`.

Amendments agreed with the rule (from the dry run, 2026-11-22):
1. **Thermal condition: turbo off** (`NO_TURBO=1`, plan decision 8). The condition below is
   therefore "as-shipped cooling, mains, `performance` governor, turbo off". With turbo on, the dry
   run sat at the CPU's thermal limit (95 C median, continuous throttling). The Pi outcomes it is
   compared with are its cooled, fixed-clock ones.
2. **Energy: RAPL package only.** The psys (whole-platform) counter reads about 0.3 W in every
   phase on this laptop, so it is not reported.
3. **Kernel parity** (plan decision 5): every kernel boots with `module_blacklist=i915
   transparent_hugepage=never`. A run without both is INVALID.

## What is compared

- Three kernels (`6.12.105-{voluntary,preempt,rt}-v2`, HZ=1000), one condition (as-shipped cooling,
  mains, `performance` governor, turbo off: amendment 1), stress-ng at the same intensity as the
  Pi (every logical CPU busy).
- Runs come in **rounds of three** (one per kernel, order rotating), 10 rounds. A round counts only if
  all three runs are VALID; the sequencer repeats an INVALID run in place so rounds stay complete.
- Results are reported for this platform alone and **never pooled** with the Pi.

## Metrics

- Primary (one per layer that exists here): cyclictest **p99.99** (all CPUs pooled) and ROS 2 loop
  **wake latency p99.9**. There is no hardware layer (no GPIO on the laptop).
- Reported, not gated: maxima, p99 / p99.9, publish-to-subscribe latency, message loss, CPU
  temperature and frequency, thermal-throttle counts, stress-ng bogo-ops/s, and RAPL package energy
  (psys is not usable here: amendment 2). RAPL is a model-based estimate on a different
  measurement path from the Pi's HAT (proposal limitation 5): never compared with the Pi.

## Comparison (per kernel pair, per primary metric)

- The **paired difference** is taken within each counted round.
- A difference is **real** only if both hold: the seeded bootstrap 95 % CI of the median paired
  difference (10,000 resamples, seed as in `analysis/baseline.py`) excludes 0, **and** the median
  paired difference is at least **10 % of this platform's median PREEMPT_RT value** for that metric
  (the latency rule's smallest difference of interest, with the laptop's own reference).
- Otherwise: "no detectable difference", with the interval shown.
- The same rule is applied to stress-ng bogo-ops/s (10 % of the RT median) and to mean RAPL power per
  phase (3 %, as `paper/energy-rule.md`), reported as secondary results.

## Generality check (the question this replication answers)

For each kernel pair and primary metric, the x86 outcome (better / no detectable difference) is set
next to the Pi's cooled outcome from `paper/analysis-rule.md` rule 2. "The ranking generalises" for
that pair and metric if the two outcomes are the same. This is descriptive: the platforms differ in
HZ, core count, cooling and load scaling, so a different outcome is reported, not explained away.

## Deviation X1 (2026-11-22, user in chat; after attempt 1, before any counted run)

The rounds switch kernels with **kexec** (`harness/x86/kexec-into.sh`), with no firmware reboots.
Each switch shuts the services down cleanly and starts the next kernel with the same command line
as its GRUB entry. The **30 runs start fresh**.

Why: attempt 1 (started 2026-11-22 02:25 with firmware reboots between runs) stalled overnight.
The ASUS firmware did not keep "ubuntu" first in its boot order: at one reboot it started the USB
installer, and the next morning Windows was first again, although "ubuntu" had been set first.
Attempt 1's runs are kept on the laptop (`/var/lib/rtstudy-x86/attempt1-*`) and on the stick
(`rtx86/logs/collect-*/var-lib-rtstudy-x86/`, copied before archiving) and reported, but none is
counted. The difference from the Pi, which did full reboots, is stated in the method: on x86 the
firmware is not re-run between runs.

## Run record: first kexec start (2026-11-28) — E1 not started

Evidence: `data/raw/x86-kexec-start-2026-11-28/` (restart log, and the `x86-inspect.sh` output of
2026-11-29 02:46 with the journals of the boots involved).

- **03:06–03:08 IST.** `x86-restart.sh` ran without error. Attempt 1 was archived (7 run
  directories), kexec-tools 2.0.28 was installed, and the RTC was set from NTP. `repo.tar` passed
  its sha256 check (commit `82c68c2`). Room: fan on, AC off, window closed.
- **03:08:53.** The kexec into `6.12.105-preempt-v2` worked: the boot-time check logged "running
  6.12.105-preempt-v2, expected 6.12.105-preempt-v2" and began its 180 s settle.
- **The screen stayed frozen** on the last shutdown messages. At 03:08:54, nouveau oopsed while
  initialising the GA104 GPU ("BUG: unable to handle page fault", "Oops: 0000 [#1]"), in the
  udev worker during `nvkm_acr_oneinit`. The firmware does not reset the GPU across a kexec. The
  oops took the console with it. There is no oops in the GRUB-started boots before and after it.
- **03:12:46.** Seeing no login prompt, the user pressed the power button. The journal shows a clean
  systemd power-off, not a hard cut. The check run (`check-x86-20261128T031156`) was in its 60 s
  grace before phase 1 and ended ABORTED (exit 143). Nothing was measured.
- **2026-11-29 02:44–02:46.** On the next boot (GRUB, voluntary kernel), the check's attempt 2
  began its settle. `x86-inspect.sh` stopped it and disarmed the check (`PENDING` renamed), so
  nothing starts by itself.

Consequence: as frozen, every kexec'd kernel would run its measurements after a kernel oops in the
GPU driver, with no display. No counted run may start like that. A fix is needed and is a
deviation for the user to decide.

## Deviation X2 (2026-11-29, user in chat: "Yes, prepare X2"; before any counted run)

**nouveau is blacklisted on every kernel.** The kernel-parity command line becomes
`module_blacklist=i915,nouveau transparent_hugepage=never` (`REQUIRED_CMDLINE`, params re-frozen
"FROZEN 2026-11-29 (X2)"; nothing else in the params changed). The GPU then has no driver. The
screen stays on the firmware framebuffer, which the kexec'd kernel is handed, so the screen should
survive kexec. That is not yet seen on the hardware: the boot-time check's banner will show it.

**Two validity checks are added to `run-x86.sh`.** A run is INVALID if nouveau is loaded, or if
the kernel has oopsed (taint bit D) since boot or during the run. Every run records
`nouveau_loaded`, `kernel_tainted_start` and `kernel_tainted_end`. The WSL harness test covers the
new cases (all pass).

**Applying it on the laptop:** `setup/x86-x2-apply.sh` (run once from the stick) puts the new
command line into the GRUB drop-in, runs update-grub and checks every study kernel's GRUB line.
Then the laptop is rebooted, so the first kernel already runs without nouveau. `x86-restart.sh`
now stops unless the running boot has the X2 command line and nouveau is not loaded. It needs the
internet only if kexec-tools is missing.

**Effect on the comparison:** all three kernels run under the same command line, and attempt 1
(not counted) had nouveau loaded. The dGPU without a driver is not power-managed. Any extra heat
from it affects all three kernels alike and is not measured separately.

## Run record: E1 (2026-11-29) — complete, 30 of 30 VALID

Evidence: `data/raw/x86-e1-2026-11-29/`. It holds:
- the X2 apply log;
- the restart log;
- the boot-time check;
- the sequencer's directory, with `seq.log`, the room record and all run directories.

Byte-identical to the stick. The step-2 evidence copy `collect-20261129T031249` (330 MB, mostly
attempt 1) stays on the stick.

**Start**
- **03:09 IST:** `x86-x2-apply.sh` set the X2 line and checked it for all three kernels. The laptop was then rebooted.
- **03:12–03:14:** `x86-restart.sh` passed its X2 check ("this boot has … and nouveau is not loaded"), with kexec-tools already installed and `repo.tar: OK` at commit `e480301`. Room: fan on, AC off, window closed.

**Boot-time check (kexec into PREEMPT):** started 03:15, and the check run was VALID at 03:21. Max package 73 °C; core throttle events 4 → 4.

**Rounds:** 03:21:41 to 15:38:39, in 10 rounds. All 30 runs were VALID at their first attempt, with no repeats. The sequencer copied the results to the stick and returned to Windows. The user reports no key was pressed after the start.

**Conditions in every run** (from `manifest.env` and `watchdog.csv`):
- kernel as expected, with the X2 command line;
- `nouveau_loaded=0`;
- taint 0 at start and end;
- turbo off;
- mains at start and end;
- no login;
- start temperature 50–55 °C;
- max package temperature 72–76 °C;
- no core throttle event during any run (count before = after).

One harness hash (`700531e5`) and one params hash (`d02fa227`, the params of commit `e480301`) across all 30.

**Analysis:** `analysis/x86_compare.py` (its 23 tests pass) gave `data/derived/x86-compare.md` and
`x86-runs.csv`, with 10 counted rounds. The script's header still names only deviation X1. X2
changes no analysis step.
- **cyclictest p99.99:** rt is better than both voluntary and preempt, and preempt is better than voluntary. Medians: 234, 184.5 and 15 µs.
- **ROS 2 wake p99.9:** no detectable difference for any pair. Medians: 10.6, 10.0 and 11.3 µs.
- **Generality check against the Pi's cooled outcomes:**
  - same for voluntary vs rt and preempt vs rt (cyclictest);
  - same for preempt vs rt (ROS 2 wake);
  - different for voluntary vs preempt (cyclictest: x86 preempt better, Pi none);
  - different for voluntary vs preempt and voluntary vs rt (ROS 2 wake: x86 none, Pi preempt and rt better).
- **Secondary:**
  - RAPL package power: no detectable difference in either phase.
  - stress-ng cpu and vm: no detectable difference.
  - stress-ng iomix: voluntary and preempt are higher than rt in both phases (e.g. phase 1 medians 245, 248, 171 bogo-ops/s).

## Laptop maintenance after E1 (2026-11-29): battery charge cap under Linux. Not a deviation

All 30 E1 runs record `charge_end_threshold=100`. Battery at run start was 100 % in 29 runs and 91 %
in one (`battery_capacity_pct` in each `manifest.env`; the boot-time check run: 89 %). The cause is
the Linux asus-wmi driver: it writes 100 to the firmware charge limit when it registers the
battery, so at every boot and every kexec. Windows holds the laptop at 80 %.

`setup/x86-charge-cap.sh` (user in chat: "Yes, add it") installs a boot-time oneshot that sets
the limit back to 80 % on every boot and kexec. It is run once from the stick after E1. E1 data is
unchanged. Any later x86 run records `charge_end_threshold=80` instead of 100. Say so before
comparing such a run with E1.
