# E3 part 1: does the iomix slowdown follow the DDS transport? (rule)

Status: **AGREED 2026-11-26** (user in chat, "Agree, start E3 tonight"; room: ceiling fan on, AC off,
window closed). Written before any E3 data exists. It is exploratory and part of the journal
extension (`paper/journal-extension-plan.md`, E3), and it changes no campaign result.

- Script: `harness/diag/iomix-check.sh`, with variants S and U added.
- Analysis: `analysis/iomix_check.py --rule3`, written before the main data are looked at.

## Why

Under PREEMPT_RT, the iomix stressor did about 40 % fewer operations per CPU second in phase 2. The
second iomix check (`paper/iomix-check2-rule.md`) showed this needs the ROS 2 workload. It is not
caused by the middleware's real-time priority.

In that check, NET_RX softirqs were 14,094 per run with ROS 2 against 402 without. Over a 600 s run,
that is only about 23 per second, against 1,000 messages per second. So it is open whether the
messages cross the kernel's network stack (UDP loopback) or go through Fast DDS shared memory.
Forcing the transport tests whether the slowdown follows the data path.

## Design

- **Kernel and setup.** The PREEMPT_RT kernel (6.12.105-rt-v2+), in the cooled setup, with the same
  load, 600 s phase, 85 °C abort and restore-on-exit as checks 1 and 2.
- **Variants.** All ROS 2 variants keep the middleware at SCHED_FIFO `DDS_PRIO` (45) and the
  campaign's `ROS_AUTOMATIC_DISCOVERY_RANGE=LOCALHOST`.
  - **A:** campaign phase 2, with Fast DDS default transports (shared memory and UDPv4).
  - **S:** as A, with `FASTDDS_BUILTIN_TRANSPORTS=SHM`, shared memory only.
  - **U:** as A, with `FASTDDS_BUILTIN_TRANSPORTS=UDPv4`, UDP only.
  - **C:** stress-ng alone.
- **Pilot (not counted).** One run of each of A, S, U and C, with 120 s phases.
- **Main.** 5 runs per variant, 20 runs, in this order:
  `A S U C S C A U U A C S C U S A A U C S` (five rounds; each variant once per round). That is
  about 4 h.
- **Recorded per run.** As in check 2, plus the transport setting in `run.env`.
- **No contact.** Nothing contacts the laptop while the sequence runs.

## Pilot gate (before the main sequence starts)

The transport switch must demonstrably take effect, and messages must flow:

1. **S takes effect.** S's NET_RX softirq rate is at most 2 × C's rate + 5 per second.
2. **U takes effect.** U's NET_RX softirq rate is at least 10 × A's rate.
3. **Messages flow.** In S and U, the subscriber recorded at least 99 % as many messages as the
   loop's cycles.

If a condition fails, the main sequence does not start. The result is reported, and any changed
design (for example, a different way to force the transport) is agreed in chat before it runs.

## Analysis rule (fixed now)

The primary metric is iomix bogo-ops per CPU second, bogo_ops / (usr + sys), per run, as in checks
1 and 2.

1. **Effect present.** A's median ≤ 4,442 (0.9 × 4,936), as in check 2. Otherwise the result is
   "effect not present in this session", and nothing below is concluded.
2. **Comparisons with A.** S vs A, U vs A and C vs A, each exactly as in check 2. Two variants
   differ only if their 5-run ranges do not overlap **and** their medians differ by at least 10 %
   of A's median.
3. **Interpretation.** These statements are fixed before the data, and only the matching one is
   reported:
   - **S above A and U like A:** under shared memory only, the slowdown shrinks. The UDP/network
     path is implicated.
   - **U below A and S like A:** under UDP only, the slowdown grows. The network path adds to it,
     but it is not needed for it.
   - **S like A and U like A:** the slowdown does not follow the transport. It comes from the ROS 2
     workload itself (loop, publisher, executor and middleware threads), not the data path.
   - **Any other pattern** is reported as observed, without a causal reading.
   - **C vs A** repeats check 2's test. It is expected to differ, and is reported either way.
4. **Descriptive measures.** For every variant, report:
   - NET_RX and other softirq counts per second;
   - kernel-thread CPU time;
   - messages delivered;
   - each stressor's CPU share.

## Pilot 1 outcome (2026-11-26 00:16-00:27 IST)

`data/raw/e3-pilot-20261125T1845`, `data/derived/e3-pilot-20261125T1845.md`. Result: **GATE FAIL**,
so the main sequence did not start.

- NET_RX per second: A 25.3, S 25.3, U 25.3, C 0.0.
- Delivered: S 100 %, U 100 %.

The environment variable had no effect. The likely reason is that, with the LOCALHOST discovery
range, the middleware supplies its own transports, and Fast DDS reads the variable only for its
built-in ones.

Descriptively, about 25 NET_RX/s against 1,000 messages/s means the data almost certainly already
travel through shared memory in A.

## Deviation E3-D1 (AGREED 2026-11-26, user in chat "Agree, run the new pilot"; written before any E3-D1 data)

Two other ways to force the transport are tested in a second pilot. The main sequence then uses the
first method that passes, in this order of preference: XML, then subnet.

**XML method** (preferred, because it keeps the campaign's LOCALHOST range). The Fast DDS default
participant profile is loaded through `FASTRTPS_DEFAULT_PROFILES_FILE`, with built-in transports
off.
- **X:** shared memory only (`harness/diag/e3-shm-only.xml`).
- **Y:** UDPv4 only, restricted to loopback (`harness/diag/e3-udp-only.xml`).
- Reference: **A**.

**Subnet method.** The discovery range is SUBNET, the ROS 2 default, so that the variable applies.
- **D:** defaults.
- **V:** `FASTDDS_BUILTIN_TRANSPORTS=SHM`.
- **W:** `=UDPv4`.
- Reference: **D**, because it shares the range.

All variants keep middleware FIFO 45 and everything else as in A.

**Pilot 2.** One run each of `A X Y D V W C`, with 120 s phases. The gate is applied to each method:
- the SHM variant's NET_RX/s ≤ 2 × C + 5;
- the UDP variant's NET_RX/s ≥ 10 × the method's reference;
- both deliver ≥ 99 % of messages.

**Main sequence** for the chosen method, with 600 s phases and 5 runs per variant:
- **XML (20 runs):** `A X Y C X C A Y Y A C X C Y X A A Y C X`.
- **Subnet (25 runs):** `A D V W C V W C A D C A D V W D V W C A W C A D V`.

If neither method passes, nothing more runs, and the result is reported.

**Pilot 2 outcome** (2026-11-26 00:49-01:11 IST). Sources: `data/raw/e3-pilot2-20261125T1919`,
`data/derived/e3-pilot2-20261125T1919.md`.

| Method | Variants | NET_RX per second | Result |
|---|---|---|---|
| XML | A, X, Y | 25.9, 25.8, 51.3 | **fail**: the profile is overridden under LOCALHOST |
| Subnet | D, V, W | 4.9, 0.5, 1,054.4 | **pass** |

C's rate was 1.2 per second, and every message was delivered (Y 99.22 %).

So the main sequence uses the **subnet method**. It started at 01:16 IST as
`/var/lib/rtstudy/e3-main-20261125T1946`.

**Incident.** At 01:10:43 the laptop opened an SSH session to the Pi during pilot 2's last run (C),
11 s before it ended. The end time had been underestimated. The session's packets fall inside
C's NET_RX window, and C is the gate's baseline. Checked against pilot 1's C (0.0 per second), V's
gate condition still passes (0.5 ≤ 5), so the choice of method does not depend on it. Pilot 2 is not
counted data.

**Analysis.** As in steps 1-4 above, with the method's variants in place of S and U, and the
method's reference in place of A for the transport comparisons. Step 1 (effect present) always
uses A. In the subnet method, D vs A (the effect of the range alone) is reported descriptively.
The script is `analysis/iomix_check.py --rule3 --method xml|subnet`.

## Main sequence outcome (2026-11-26 01:16-06:03 IST, kernel 6.12.105-rt-v2+)

Sources: `data/raw/e3-main-20261125T1946` (25 runs, `END` present, no `ABORTED`, cleanup
re-enabled the thermal zone), `data/derived/e3-main-20261125T1946.md`. Produced by
`analysis/iomix_check.py data/raw/e3-main-20261125T1946 --rule3 --method subnet`. The laptop did
not contact the Pi during the sequence; its end was detected by the Pi's Wi-Fi answering a ping
after cleanup (06:04:47 IST).

| Variant | Ops per CPU s, median (min-max) | NET_RX per s | Delivered |
|---|---|---|---|
| A (campaign settings) | 3,036 (3,000-3,131) | 23.2 | 100 % |
| D (SUBNET, default transports) | 3,033 (2,932-3,086) | 4.0 | 100 % |
| V (SUBNET, shared memory only) | 3,007 (2,890-3,094) | 0.5 | 100 % |
| W (SUBNET, UDPv4 only) | 3,072 (3,008-3,086) | 1,076.1 | 100 % |
| C (stress alone) | 4,383 (4,373-4,547) | 0.6 | n/a |

1. **Effect present:** A's median 3,036 ≤ 4,442, so the result is interpretable.
2. **Comparisons** (threshold 304, 10 % of A's median): V like D; W like D; C above A. D vs A
   (range alone, descriptive): no difference.
3. **Interpretation (the matching fixed statement):** the slowdown does not follow the transport.
   It comes from the ROS 2 workload itself (loop, publisher, executor and middleware threads), not
   the data path. W moved about 1,000 NET_RX softirqs per second more than V, with no change in
   iomix throughput.
4. **Descriptive:** the hottest run peaked at 62.8 °C. The ARM clock never dropped below
   2,400 MHz, and every run ended with throttle flags 0x0. Per-run medians of HRTIMER softirqs were about 169,000 with ROS 2 and 289,000 for
   C; the full table is in the derived file.

Not conditions of the rule, noted for the record: the laptop's Ethernet adapter carries a gateway
and DNS entry (172.16.99.1) that does not exist. It makes the laptop send ARP broadcasts onto the
Pi's link during runs. These reach every variant alike, and C's NET_RX rate (0.6 per second) bounds
their effect. It will be fixed between sequences, not during one.

Limits: one kernel, one board, 5 runs per variant, exploratory. The part on PREEMPT (E3 part 2) and
any tracing runs get their own rule.
