# E3 part 2: the iomix transport check on the PREEMPT kernel (rule)

Status: **AGREED 2026-11-26 ~03:00 IST** (user in chat: "Agree"; also "Approve both (a) and (b)",
which approves the switch to PREEMPT with sudo and the unattended run of this sequence). Written
while E3 part 1's main sequence was still running, before any of its data were seen, and before any
part 2 data exist. Exploratory, part of
the journal extension (`paper/journal-extension-plan.md`, E3). It changes no campaign result.

## Question

Under PREEMPT_RT, iomix did about 40 % fewer operations per CPU second in the campaign's phase 2.
PREEMPT showed no such loss: 4,936 operations per CPU second, against RT's 2,938. Part 1
(`paper/e3-transport-rule.md`) asks, on RT, whether the slowdown follows the DDS transport. Part 2
runs the same sequence on PREEMPT. It asks:
1. Is the slowdown absent on PREEMPT in this session too?
2. Does the transport change iomix's cost on PREEMPT?

## Design

- **Kernel.** `6.12.105-preempt-v2+`, switched with `sudo -n switch-kernel.sh preempt` (sudo is
  asked for in chat). The Pi stays on this kernel for the whole sequence.
- **Everything else as part 1.**
  - Script: `harness/diag/iomix-check.sh`, unchanged.
  - Setup: cooled, 600 s phase, 85 °C abort, restore on exit.
  - Method: the subnet method (deviation E3-D1) with the same 25-run order,
    `A D V W C V W C A D C A D V W D V W C A W C A D V`, 5 runs per variant.
- **No pilot.** The subnet method passed its gate on RT, and the gate is re-checked on part 2's own
  data (below).
- **No contact.** Nothing contacts the Pi while the sequence runs. Its end is detected by the Pi's
  Wi-Fi address answering after cleanup, or else by the computed end time with a 20 % margin.

## Analysis rule (fixed now)

The metric is iomix bogo-ops per CPU second, as in part 1. The comparison test is part 1's: two
variants differ only if their 5-run ranges do not overlap **and** their medians differ by at least
10 % of the reference median.

0. **Gate, on part 2's own data.** The pilot-2 conditions must hold on the per-variant medians:
   - V's NET_RX per second ≤ 2 × C's + 5;
   - W's NET_RX per second ≥ 10 × D's;
   - V and W deliver ≥ 99 % of messages.

   If the gate fails, steps 2 and 3 are reported as observed, without the readings below.
1. **Slowdown on PREEMPT.** It is "present on PREEMPT in this session" if A's median ≤ 4,442
   (0.9 × 4,936), and "absent on PREEMPT" otherwise. Absent is the expected result. Unlike part 1,
   the steps below are reported either way.
2. **C vs A.** As in check 2. This tests whether ROS 2 lowers iomix's ops per CPU second on PREEMPT
   at all.
3. **Transport, against D.** These readings are fixed now; only the matching one is reported:
   - **V and W both like D:** on PREEMPT, iomix's cost does not depend on the transport.
   - **W below D, V like D:** on PREEMPT, the UDP path costs iomix CPU time, as it would on any
     kernel with network softirq work. It is not specific to RT.
   - **V above D, W like D:** shared memory only lowers iomix's cost on PREEMPT.
   - **Any other pattern** is reported as observed.
4. **RT against PREEMPT (descriptive only).** Part 1's and part 2's medians are shown side by side,
   variant by variant. The two parts run in different sessions and are not interleaved, so no rule
   is applied, and the paper says so.
5. **Descriptive measures,** as in part 1: softirqs per second, kernel-thread CPU time, messages
   delivered, each stressor's share.

**Script.** `analysis/iomix_check.py --rule3 --method subnet --kernel preempt`. The `--kernel
preempt` reading (steps 1-4) is added and tested on synthetic data before part 2's data are looked
at.

## Limits

One board, 5 runs per variant, and a different session from part 1. Exploratory.

## Run record (not part of the rule)

- **Switch.** `sudo -n switch-kernel.sh preempt` ran at 12:01 IST (config backup
  `config.txt.bak-20261126T063122`, UTC). The Pi booted `6.12.105-preempt-v2+` at 12:02 IST. The
  plan put the switch at about 06:10, right after part 1. The command was issued then but ran only at
  12:01; the Windows log shows no sleep event, and the cause is not known from here.
- **Start.** `/var/lib/rtstudy/e3-part2-20261126T0634`, first run at 12:04:42 IST. The order is as
  above, and the script's sha256 is `ef9d582e...` (identical to part 1's). The unit was started with
  `systemd-run --on-active=30` so that the launching SSH session had closed before the first
  measured window. This is procedural only; part 1 had a 25 s cool-down wait that served the same
  purpose. Idle temperature at start: 44.1 °C.
- **Room.** Fan on, AC off, window closed: the user's daytime statement. This is a warmer time of day
  than planned (afternoon instead of morning).
- **End detection.** The laptop's Wi-Fi is disconnected; the iPhone tether is on USB (172.20.10.12).
  The Pi's Wi-Fi had no address before the start. A ping watcher on the hotspot side runs from
  16:30. The computed end is 25 × 11.88 min (part 1's slowest start-to-start) × 1.2 = 357 min, so
  no contact before 18:02 IST unless the Wi-Fi answers first.

## Outcome (2026-11-26 12:04-16:52 IST, kernel 6.12.105-preempt-v2+)

Sources: `data/raw/e3-part2-20261126T0634` (25 runs, `END` present, no `ABORTED`, cleanup
re-enabled the thermal zone), `data/derived/e3-part2-20261126T0634.md`. Produced by
`analysis/iomix_check.py data/raw/e3-part2-20261126T0634 --rule3 --method subnet --kernel preempt
--part1 data/raw/e3-main-20261125T1946`. The laptop did not contact the Pi during the sequence. Its
end was detected by the Pi's Wi-Fi answering a ping through the USB tether, at 16:52:43 IST.

| Variant | Ops per CPU s, median (min-max) | NET_RX per s | Delivered |
|---|---|---|---|
| A (campaign settings) | 4,731 (4,695-4,838) | 29.3 | 100 % |
| D (SUBNET, default transports) | 4,750 (4,696-4,847) | 10.5 | 100 % |
| V (SUBNET, shared memory only) | 4,781 (4,661-4,861) | 6.3 | 100 % |
| W (SUBNET, UDPv4 only) | 4,805 (4,612-4,820) | 1,079.9 | 100 % |
| C (stress alone) | 4,194 (4,055-4,281) | 6.5 | n/a |

0. **Gate:** pass. V 6.3 ≤ 18.0 (2 × C + 5), W 1,079.9 ≥ 104.6 (10 × D), and V and W delivered
   100 % of messages.
1. **Slowdown on PREEMPT:** A's median is 4,731, above 4,442, so the slowdown is **absent on
   PREEMPT**. This is the expected result.
2. **C vs A** (threshold 473): **C below A.** ROS 2 does not lower iomix's ops per CPU second on
   PREEMPT. Reported as observed; the rule fixes no reading for this direction. Descriptively, C's
   iomix ran more ops per real second than A's (956 against 879). It did so with a larger share of
   CPU time (0.228 against 0.185), so it got fewer ops per CPU second.
3. **Transport, against D:** V like D and W like D. The matching fixed reading: on PREEMPT, iomix's
   cost does not depend on the transport.
4. **RT against PREEMPT (descriptive only, different sessions, no rule):**

   | Variant | RT part 1 median | PREEMPT part 2 median |
   |---|---|---|
   | A | 3,036 | 4,731 |
   | D | 3,033 | 4,750 |
   | V | 3,007 | 4,781 |
   | W | 3,072 | 4,805 |
   | C | 4,383 | 4,194 |

5. **Descriptive:** the hottest run peaked at 62.8 °C, the same as part 1, despite the afternoon. The
   ARM clock never dropped below 2,400 MHz, and every run ended with throttle flags 0x0. The two
   kernels count softirqs differently. PREEMPT shows no HRTIMER softirqs, because timers expire in
   hard-interrupt context, and about 660,000 RCU softirqs per run. RT shows about 169,000 HRTIMER
   softirqs and no RCU softirqs, because RCU callbacks run in kernel threads. Softirq counts are therefore
   compared within a part, not across parts.
