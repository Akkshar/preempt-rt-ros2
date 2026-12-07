#!/usr/bin/env python3
"""Summarise a harness/qos-sweep.sh result directory (pilot decision support).

    python3 analysis/qos_sweep.py data/raw/pilot-qos/qos-<UTC>

One row per run: message loss, end-to-end pub->sub latency, and the loop's own wake latency
(which must not get worse when the middleware is reprioritised).
"""
from __future__ import annotations

import sys
from pathlib import Path

import rtstats


def main(root: Path) -> int:
    rows = []
    for d in sorted(p for p in root.iterdir() if p.is_dir()):
        loop, sink = d / "ros2-loop.csv", d / "ros2-sink.csv"
        if not (loop.exists() and sink.exists()):
            rows.append((d.name, "missing output (see logs)"))
            continue
        s = rtstats.ros2_summary(loop, sink, 1000)
        lost_pct = 100 * s["ros_lost"] / s["ros_cycles"]
        rows.append((d.name,
                     f"lost {s['ros_lost']:>6}/{s['ros_cycles']} ({lost_pct:5.1f}%)  "
                     f"pubsub med {s['ros_pubsub_us_median']:8.1f}  p99 {s['ros_pubsub_us_p99']:9.1f}  "
                     f"max {s['ros_pubsub_us_max']:9.1f} us  |  "
                     f"wake p99.9 {s['ros_wake_us_p99.9']:6.1f}  max {s['ros_wake_us_max']:6.1f} us"))
    w = max(len(n) for n, _ in rows)
    for n, txt in rows:
        print(f"{n:<{w}}  {txt}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main(Path(sys.argv[1])))
