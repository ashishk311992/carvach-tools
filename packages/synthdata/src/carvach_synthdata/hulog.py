# Copyright 2026 CarVach
# SPDX-License-Identifier: Apache-2.0
"""Head-unit style log content for DLT output.

Background messages are generic infotainment chatter (boot, media, navigation,
connectivity) with variable fields, including a little benign warning and error
noise, as real logs have. Fault-driven lines come from the simulator so they
line up with the ground-truth episodes.
"""

from __future__ import annotations

import numpy as np

from carvach_synthdata.simulate import Segment
from carvach_synthdata.writers.dlt import DltRecord

SESSIONS = {"SYS": 101, "PWR": 102, "HMI": 210, "NAV": 320, "MEDI": 330, "CONN": 410, "DIAG": 520, "CANG": 610}

# (app, ctx, level, events per hour, message factory)
_PERIODIC = (
    ("MEDI", "PLAY", "info", 12.0, lambda r: ("Track changed id", int(r.integers(1000, 9999)))),
    ("NAV", "ROUT", "info", 3.0, lambda r: ("Route recalculated in", int(r.integers(120, 900)), "ms")),
    (
        "NAV",
        "TILE",
        "warn",
        2.0,
        lambda r: (f"Map tile cache miss tile=12/{int(r.integers(2800, 3000))}/{int(r.integers(1700, 1900))}",),
    ),
    ("CONN", "MQTT", "warn", 1.0, lambda r: ("MQTT keepalive missed, reconnect attempt", int(r.integers(1, 4)))),
    ("CONN", "MQTT", "info", 1.0, lambda r: ("MQTT connected to broker in", int(r.integers(80, 1500)), "ms")),
    ("HMI", "MAIN", "debug", 20.0, lambda r: ("Frame time p95", round(float(r.uniform(9.0, 24.0)), 1), "ms")),
    ("PWR", "THRM", "info", 6.0, lambda r: ("SoC die temperature", int(r.integers(48, 78)), "degC")),
    ("SYS", "AUDI", "error", 0.4, lambda r: ("Audio underrun on stream media, frames lost", int(r.integers(64, 2048)))),
)


def segment_records(seg: Segment, rng: np.random.Generator) -> list[DltRecord]:
    """DLT records for one drive segment: boot, chatter, fault lines, shutdown."""
    t0, t1 = seg.start, seg.end
    recs: list[DltRecord] = []

    def add(t: float, ecu: str, app: str, ctx: str, level: str, args: tuple[object, ...]) -> None:
        recs.append(DltRecord(t, t - t0 + 0.8, ecu, app, ctx, level, args, SESSIONS.get(app, 900)))

    boot_ms = int(rng.integers(2500, 4200))
    add(t0 + 0.05, "HU01", "PWR", "MODE", "info", ("Startup reason: ignition on",))
    add(t0 + boot_ms / 1000, "HU01", "SYS", "BOOT", "info", ("Boot complete in", boot_ms, "ms"))
    add(t0 + boot_ms / 1000 + 0.4, "HU01", "HMI", "MAIN", "info", ("Home screen ready in", boot_ms + 400, "ms"))
    add(
        t0 + float(rng.uniform(5, 15)),
        "HU01",
        "CONN",
        "LTE",
        "info",
        ("LTE attached, rssi", int(rng.integers(-105, -70)), "dBm"),
    )
    add(
        t0 + float(rng.uniform(8, 40)),
        "HU01",
        "NAV",
        "GNSS",
        "info",
        ("GNSS fix acquired, sats", int(rng.integers(6, 14))),
    )
    add(t0 + 1.0, "GW01", "CANG", "INIT", "info", ("CAN1 started at 500 kbit/s",))

    hours = max(0.0, (t1 - t0) / 3600.0)
    for app, ctx, level, rate, factory in _PERIODIC:
        n = int(rng.poisson(rate * hours))
        for t in np.sort(rng.uniform(t0 + 20, max(t0 + 21, t1 - 5), n)):
            add(float(t), "HU01", app, ctx, level, factory(rng))

    for ev in seg.log_events:
        add(ev.t, ev.ecu, ev.app, ev.ctx, ev.level, ev.args)

    add(t1 + 0.5, "HU01", "PWR", "MODE", "info", ("Shutdown requested: ignition off",))
    add(t1 + 1.2, "HU01", "SYS", "BOOT", "info", ("Persistence flushed in", int(rng.integers(40, 300)), "ms"))
    recs.sort(key=lambda r: r.time)
    return recs
