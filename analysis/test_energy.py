#!/usr/bin/env python3
"""Synthetic test of analysis/energy.py (hand-computed expectations). Uses a temp dir, never data/raw.

    python3 analysis/test_energy.py
"""
from __future__ import annotations

import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import energy  # noqa: E402

KERN = {"rt": "6.12.105-rt-v2+", "preempt": "6.12.105-preempt-v2+", "voluntary": "6.12.105-voluntary-v2+"}
HDR = "t_wall_ns,temp_mC,throttled,arm_hz,fan_state,fan_rpm,bat_mV,bat_mA,vbus_mV,vbus_mA,cell1_mV,cell2_mV,cell3_mV,cell4_mV,event"
T0 = 1_800_000_000 * 10**9
FAILS = 0


def check(name: str, ok: bool) -> None:
    global FAILS
    print(("ok   " if ok else "FAIL ") + name)
    FAILS += not ok


def make_run(raw: Path, block: str, kernel: str, ma: tuple[int, int], bat_ma: int = 0,
             status: str = "VALID", d2: bool = True, thr_before: str = "0x0", thr_after: str = "0x0",
             uv_row: int | None = None, gauge: bool = True) -> None:
    d = raw / block / f"{block}-cooled-001"
    d.mkdir(parents=True)
    (d / "STATUS").write_text(status + "\n")
    (d / "params.env").write_text("PHASE_DURATION_S=10\n")
    (d / "manifest.env").write_text(
        f"kernel={KERN[kernel]}\nharness_sha256=fde481e0test\nphase1_start_wall_ns={T0}\n"
        f"phase1_end_wall_ns={T0 + 10 * 10**9}\nphase2_start_wall_ns={T0 + 10 * 10**9}\n"
        f"phase2_end_wall_ns={T0 + 20 * 10**9}\nthrottled_before={thr_before}\nthrottled_after={thr_after}\n")
    rows = [HDR if d2 else HDR.replace("vbus_mA,", "")]
    for i in range(41):   # one sample per 0.5 s, 0..20 s
        v = ma[i % 2]
        thr = "0x50005" if i == uv_row else "0x0"
        if not gauge:   # HAT gauge absent (as since 2026-11-18): every gauge field empty
            rows.append(f"{T0 + i * 5 * 10**8},50000,{thr},2400000000,4,8200" + "," * 9)
        elif d2:
            rows.append(f"{T0 + i * 5 * 10**8},50000,{thr},2400000000,4,8200,16680,{bat_ma},15000,{v},4170,4170,4170,4170,")
        else:
            rows.append(f"{T0 + i * 5 * 10**8},50000,0x0,2400000000,4,8200,16680,{bat_ma},15000,4170,4170,4170,4170,")
    (d / "watchdog.csv").write_text("\n".join(rows) + "\n")
    (d / "stress-phase1.txt").write_text(
        "stress-ng: metrc: [1] cpu  1000  10.00  40.00  0.00  100.00  25.00\n")


def add_pmic(d: Path, core_a: tuple[float, float], n: int = 41, v3: float = 0.3) -> None:
    """pmic.csv as watchdog.sh (D4) writes it: firmware channel names, one row per sample."""
    rows = ["t_wall_ns,3V3_SYS_A,VDD_CORE_A,3V3_SYS_V,VDD_CORE_V,EXT5V_V"]
    for i in range(n):
        rows.append(f"{T0 + i * 5 * 10**8},{v3},{core_a[i % 2]},3.3,0.8,{5.1 if i == 3 else 5.15}")
    (d / "pmic.csv").write_text("\n".join(rows) + "\n")


def main() -> int:
    with tempfile.TemporaryDirectory() as td:
        raw, der = Path(td) / "raw", Path(td) / "derived"
        raw.mkdir()
        energy.RAW, energy.DERIVED = raw, der
        energy.derive.RAW = raw

        # Pilot A: mA alternating base / base + 5 (i even -> base, 21 of 41 samples) -> min gap 5 mA,
        # median = base -> step 0.5 % (<= 1 %). Bases 1000 / 1010 / 990 -> CV ~1 % (< 1.5 %). Pack idle.
        for i, b in enumerate((1000, 1010, 990)):
            make_run(raw, f"pa{i}", "preempt", (b, b + 5))
        r = energy.run_record(next((raw / "pa0").iterdir()))
        check("pilot: min gap 5 mA", r["vbus_mA_min_gap"] == 5)
        check("pilot: median 1000 mA", r["vbus_mA_median"] == 1000)
        check("pilot: step = 0.5 %", abs(r["vbus_step_frac"] - 0.005) < 1e-12)
        # sys power: trapezoid mean of 15.000 / 15.075 W alternating = 15.0375 W
        check("pilot: sys_power_W_mean 15.0375", abs(r["sys_power_W_mean"] - 15.0375) < 1e-9)
        check("pilot: pack share 0", r["pack_share_sample_median"] == 0)
        check("pilot: J per bogo-op = p1 W / 100", abs(r["J_per_cpu_bogo_op_p1"] - r["sys_power_W_p1"] / 100) < 1e-12)
        check("pilot A passes", energy.pilot(["pa0", "pa1", "pa2"]) == 0)

        # Pilot B: pack charging 60 mA at 16.68 V = 1.0 W of ~16 W input -> ~6.6 % -> gate 2 FAIL.
        for i in range(3):
            make_run(raw, f"pb{i}", "rt", (1060, 1070), bat_ma=60)
        check("pilot B (pack share) fails", energy.pilot(["pb0", "pb1", "pb2"]) == 3)

        # Pilot C: noise 1.00 / 1.05 / 0.95 -> CV 5 % -> FAIL. Pilot D: pre-D2 logs -> FAIL.
        for i, s in enumerate((1.00, 1.05, 0.95)):
            make_run(raw, f"pc{i}", "rt", (round(1000 * s), round(1010 * s)))
        check("pilot C (noise) fails", energy.pilot(["pc0", "pc1", "pc2"]) == 3)
        for i in range(3):
            make_run(raw, f"pd{i}", "rt", (1000, 1010), d2=False)
        check("pilot D (no vbus_mA) fails", energy.pilot(["pd0", "pd1", "pd2"]) == 3)
        # Pilot E: 1000/1011 mA -> step 1.1 % -> gate 1 FAIL.
        for i in range(3):
            make_run(raw, f"pe{i}", "rt", (1000, 1011))
        check("pilot E (resolution) fails", energy.pilot(["pe0", "pe1", "pe2"]) == 3)

        # D3 gate 4. F: as A, plus a 4th, INVALID attempt with one UV-now sample -> gate 4 FAIL
        # although the three VALID runs are clean. G: as A but run 2 started with sticky 0x50000 ->
        # that run is not usable (2 usable -> gate 3 FAIL) and gate 4 FAIL.
        for i, b in enumerate((1000, 1010, 990)):
            make_run(raw, f"pf{i}", "preempt", (b, b + 5))
        make_run(raw, "pf3", "preempt", (1000, 1005), status="INVALID under-voltage flag set", uv_row=7,
                 thr_after="0x50005")
        check("pilot F (UV in an INVALID attempt) fails", energy.pilot(["pf0", "pf1", "pf2", "pf3"]) == 3)
        mdf = (der / "pilot-pooled-energy-summary.md").read_text()
        check("pilot F: gate 4 FAIL names the run", "| 4 supply (D3) | FAIL | under-voltage in pf3-cooled-001" in mdf)
        check("pilot F: gate 4 counts the UV sample", "throttled_after=0x50005, 1 UV-now samples" in mdf)
        check("pilot F: gates 1-3 still PASS", mdf.count("| PASS |") == 3)
        for i, b in enumerate((1000, 1010, 990)):
            tb = "0x50000" if i == 1 else "0x0"
            make_run(raw, f"pg{i}", "preempt", (b, b + 5), thr_before=tb, thr_after=tb)
        check("pilot G (sticky at start) fails", energy.pilot(["pg0", "pg1", "pg2"]) == 3)
        r = energy.run_record(next((raw / "pg1").iterdir()))
        check("pilot G: sticky-start run not usable", not energy.usable(r))
        check("pilot G: uv_events lists both flags",
              energy.uv_events(r) == ["throttled_before=0x50000", "throttled_after=0x50000"])
        mdg = (der / "pilot-pooled-energy-summary.md").read_text()
        check("pilot G: usable 2", "usable (VALID, D2 telemetry, throttled_before 0x0): 2." in mdg)
        energy.pilot(["pa0", "pa1", "pa2"])
        mda = (der / "pilot-pooled-energy-summary.md").read_text()
        check("pilot A: gate 4 PASS", "| 4 supply (D3) | PASS |" in mda)
        check("missing throttled value fails safe", energy.hexint("") == 0xFFFFFFFF)

        # Block: rounds 1-4. preempt = rt * 1.05 (real, > 3 %), voluntary = rt * 1.01 (below SDI).
        # Round 4 room changed; round 5 has an INVALID run; round 6 not in the room log.
        # Round 8: preempt run started with sticky 0x50000 (D3) -> excluded.
        base = {1: 1000, 2: 1004, 3: 996, 4: 1000, 5: 1000, 6: 1000, 7: 1000, 8: 1000}
        for rnd, b in base.items():
            for k, s in (("rt", 1.00), ("preempt", 1.05), ("voluntary", 1.01)):
                st = "INVALID x" if (rnd == 5 and k == "rt") else "VALID"
                tb = "0x50000" if (rnd == 8 and k == "preempt") else "0x0"
                make_run(raw, f"energy-9-r{rnd:02d}-{k}", k, (round(b * s), round(b * s) + 2), status=st,
                         thr_before=tb, thr_after=tb)
        (raw / "energy-9-sessions").mkdir()
        (raw / "energy-9-sessions" / "room-log.csv").write_text(
            "session,first_round,last_round,fan,ac,window,changed_rounds,note\n"
            "1,1,5,off,on 24C,closed,4,test\n"
            "2,7,7,off,on 24C,closed,,test\n"
            "3,7,7,on,off,open,,test\n"
            "4,8,8,off,on 24C,closed,,test\n")
        check("block: glob skips the sessions folder", energy.main(["block", "--glob", "energy-9-r*"]) == 0)
        md = (der / "energy-9-energy-summary.md").read_text()
        check("block: counted rounds 1, 2, 3", "counted rounds: 3 (1, 2, 3)" in md)
        check("block: round 4 room change", "round 4: room state changed" in md)
        check("block: round 5 invalid", "round 5: not exactly one VALID" in md)
        check("block: round 6 not noted", "round 6: room state not noted" in md)
        check("block: round 7 spans differing sessions", "round 7: round spans sessions" in md)
        check("block: round 8 sticky start excluded (D3)",
              "round 8: not exactly one VALID D2 run with clear start flags" in md)
        lines = md.splitlines()
        prim = lines[:next(i for i, l in enumerate(lines) if l.startswith("### Secondary"))]
        pr = next(l for l in prim if l.startswith("| preempt - rt "))
        vr = next(l for l in prim if l.startswith("| voluntary - rt "))
        check("block: preempt - rt real", pr.endswith("| real difference |"))
        check("block: voluntary - rt not detectable", vr.endswith("| no detectable difference |"))

        # --- D4: PMIC rail power (--source pmic) ---
        energy.SOURCE = "pmic"
        # Q: 3 clean runs; VDD_CORE 2.000/2.002 A alternating at 0.8 V + 3V3_SYS 0.3 A at 3.3 V.
        # Per sample: 1.6 / 1.6016 W + 0.99 W. Trapezoid mean over 41 samples alternating
        # (2.59, 2.5916): 40 intervals, each mean 2.5908 -> 2.5908 W. Step: core gap 0.002 A x 0.8 V
        # = 0.0016 W; 3V3 has one value (no gap) -> 0.0016 / median -> ~0.062 %.
        for i, base in enumerate((2.000, 2.010, 1.990)):
            make_run(raw, f"pq{i}", "rt", (1000, 1005))
            add_pmic(next((raw / f"pq{i}").iterdir()), (base, base + 0.002))
        r = energy.run_record(next((raw / "pq0").iterdir()))
        check("pmic: mean 2.5908 W", abs(r["pmic_W_mean"] - 2.5908) < 1e-9)
        check("pmic: rails summed are VDD_CORE and 3V3_SYS (EXT5V not paired)", r["pmic_rails"] == "3V3_SYS VDD_CORE")
        check("pmic: coverage 100 %", r["pmic_coverage"] == 1.0)
        check("pmic: step 0.0016 W / median", abs(r["pmic_step_frac"] - 0.0016 / r["pmic_W_median"]) < 1e-12)
        check("pmic: J per bogo-op from pmic p1", abs(r["J_per_cpu_bogo_op_p1"] - r["pmic_W_p1"] / 100) < 1e-12)
        check("pmic: ext5v min", r["ext5v_V_min"] == 5.1)
        check("pmic pilot Q passes", energy.pilot(["pq0", "pq1", "pq2"]) == 0)
        mdq = (der / "pilot-pooled-energy-summary.md").read_text()
        check("pmic pilot shows coverage gate", "| 2 coverage (D4) | PASS |" in mdq)
        # R: one run logged PMIC for only 30 of 41 samples -> gate 2 FAIL and that run not usable.
        for i, base in enumerate((2.000, 2.010, 1.990)):
            make_run(raw, f"pr{i}", "rt", (1000, 1005))
            add_pmic(next((raw / f"pr{i}").iterdir()), (base, base + 0.002), n=30 if i == 1 else 41)
        check("pmic pilot R (coverage) fails", energy.pilot(["pr0", "pr1", "pr2"]) == 3)
        check("pmic: low-coverage run not usable", not energy.usable(energy.run_record(next((raw / "pr1").iterdir()))))
        # T (added 2026-11-19 after pilot-energy-pmic-1 crashed the gate check): the HAT gauge is
        # absent, so every gauge field is empty; the HAT-only gate-3 code must not run on None.
        for i, base in enumerate((2.000, 2.010, 1.990)):
            make_run(raw, f"pt{i}", "rt", (1000, 1005), gauge=False)
            add_pmic(next((raw / f"pt{i}").iterdir()), (base, base + 0.002))
        check("pmic: gauge-absent run usable", energy.usable(energy.run_record(next((raw / "pt0").iterdir()))))
        check("pmic pilot T (gauge absent) passes", energy.pilot(["pt0", "pt1", "pt2"]) == 0)
        mdt = (der / "pilot-pooled-energy-summary.md").read_text()
        check("pmic pilot T: gate 3 on pmic_W_mean", "| 3 noise | PASS | CV of pmic_W_mean" in mdt)
        # S: no pmic.csv at all -> not usable under pmic.
        make_run(raw, "ps0", "rt", (1000, 1005))
        check("pmic: run without pmic.csv not usable", not energy.usable(energy.run_record(next((raw / "ps0").iterdir()))))
        # Block under pmic: preempt draws 5 % more on the core rail than rt -> real; voluntary +0.5 % -> not.
        for rnd in (1, 2, 3):
            for k, s in (("rt", 1.000), ("preempt", 1.05), ("voluntary", 1.005)):
                name = f"energy-7-r{rnd:02d}-{k}"
                make_run(raw, name, k, (1000, 1005), gauge=(rnd != 2))   # round 2: gauge absent
                c = 2.0 * s + 0.004 * rnd
                add_pmic(next((raw / name).iterdir()), (c, c + 0.002), v3=0.0)
        (raw / "energy-7-sessions").mkdir()
        (raw / "energy-7-sessions" / "room-log.csv").write_text(
            "session,first_round,last_round,fan,ac,window,changed_rounds,note\n1,1,3,on,off,closed,,test\n")
        energy.main(["block", "--source", "pmic", "--glob", "energy-7-r*"])
        md7 = (der / "energy-7-energy-summary.md").read_text()
        check("pmic block: counted rounds 1, 2, 3", "counted rounds: 3 (1, 2, 3)" in md7)
        check("pmic block: primary is PMIC rail power", "Primary: PMIC rail power (D4)" in md7)
        p7 = md7.splitlines()
        p7 = p7[:next(i for i, l in enumerate(p7) if l.startswith("### Secondary"))]
        check("pmic block: preempt - rt real", next(l for l in p7 if l.startswith("| preempt - rt ")).endswith("| real difference |"))
        check("pmic block: voluntary - rt not detectable",
              next(l for l in p7 if l.startswith("| voluntary - rt ")).endswith("| no detectable difference |"))
        energy.SOURCE = "hat"
    print("FAILURES:", FAILS)
    return 1 if FAILS else 0


if __name__ == "__main__":
    sys.exit(main())
