# Copyright 2026 CarVach
# SPDX-License-Identifier: Apache-2.0
"""Fault library: what can be injected, and how fault instances are planned.

Every injected fault becomes a :class:`FaultInstance` (one row in ``labels.csv``).
Faults that show up as discrete episodes (dropouts, CAN loss, crashes, DTCs,
warnings) also produce :class:`Episode` rows in ``fault_events.csv`` with exact
start and end times, so an analyser can be scored against ground truth.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import TYPE_CHECKING, Any

import numpy as np

if TYPE_CHECKING:
    from carvach_synthdata.scenario import Scenario

FAULT_TYPES: dict[str, str] = {
    "lv_battery_decline": "12 V battery losing capacity: resting voltage falls day by day until "
    "key-on voltage drops below 11.8 V and DTC P0562 sets",
    "brake_pad_wear": "Brake pads wearing faster than normal: more pedal for the same "
    "deceleration, then a wear warning and DTC",
    "cell_imbalance": "One weak cell group: the min-max cell voltage spread grows, worst under load",
    "sensor_dropout": "Intermittent wheel speed sensor: bursts of invalid readings (0xFFFF raw)",
    "can_loss": "Intermittent CAN reception loss: one message, or the whole bus, goes missing for short bursts",
    "hu_app_crash": "Head-unit application crashes and watchdog restarts",
}

# Cyclic messages that can_loss may drop, by frame id.
CAN_LOSS_TARGETS = (0x101, 0x102, 0x201, 0x301)
CRASH_PROCESSES = ("media_player", "nav_engine", "voice_assist")
WHEELS = ("FL", "FR", "RL", "RR")


@dataclass
class FaultInstance:
    fault_id: str
    vehicle_id: str
    type: str
    start_time: float  # epoch seconds, UTC
    params: dict[str, Any] = field(default_factory=dict)

    def days_since_start(self, t: float) -> float:
        return max(0.0, (t - self.start_time) / 86400.0)

    def active(self, t: float) -> bool:
        return t >= self.start_time


@dataclass
class Episode:
    fault_id: str
    vehicle_id: str
    type: str
    kind: str  # e.g. "dropout", "can_gap", "crash", "dtc", "warning"
    start_time: float
    end_time: float
    detail: str = ""


def default_params(fault_type: str, rng: np.random.Generator) -> dict[str, Any]:
    """Seeded defaults for each fault type. Scenario ``params`` override these."""
    if fault_type in ("lv_battery_decline", "brake_pad_wear", "cell_imbalance"):
        return {"days_to_symptom": round(float(rng.uniform(0.5, 1.5)), 3)}
    if fault_type == "sensor_dropout":
        return {
            "wheel": str(rng.choice(WHEELS)),
            "episodes_per_hour": 6.0,
            "growth_per_day": 1.0,
            "duration_s": [0.5, 6.0],
        }
    if fault_type == "can_loss":
        bus = bool(rng.random() < 0.2)
        return {
            "target": "bus" if bus else int(rng.choice(CAN_LOSS_TARGETS)),
            "episodes_per_hour": 6.0,
            "duration_s": [0.4, 3.0],
        }
    if fault_type == "hu_app_crash":
        return {"process": str(rng.choice(CRASH_PROCESSES)), "episodes_per_hour": 3.0}
    raise ValueError(f"unknown fault type {fault_type!r}")


def plan_faults(
    scenario: Scenario,
    vehicle_ids: list[str],
    run_start: float,
    rng: np.random.Generator,
) -> list[FaultInstance]:
    """Turn the scenario's fault specs into concrete, seeded fault instances."""
    out: list[FaultInstance] = []
    for spec in scenario.faults:
        if isinstance(spec.vehicles, list):
            chosen = [str(v) for v in spec.vehicles]
            missing = set(chosen) - set(vehicle_ids)
            if missing:
                raise ValueError(f"fault {spec.type}: unknown vehicle id(s) {sorted(missing)}")
        else:
            count = min(int(spec.vehicles), len(vehicle_ids))
            idx = rng.choice(len(vehicle_ids), size=count, replace=False)
            chosen = [vehicle_ids[i] for i in sorted(idx)]
        for vid in chosen:
            if isinstance(spec.start_day, (list, tuple)):
                day = float(rng.uniform(float(spec.start_day[0]), float(spec.start_day[1])))
            else:
                day = float(spec.start_day)
            params = default_params(spec.type, rng)
            params.update(spec.params)
            out.append(
                FaultInstance(
                    fault_id=f"F{len(out) + 1:04d}",
                    vehicle_id=vid,
                    type=spec.type,
                    start_time=run_start + day * 86400.0,
                    params=params,
                )
            )
    return out


def poisson_windows(
    rng: np.random.Generator,
    t0: float,
    t1: float,
    rate_per_hour: float,
    duration_s: tuple[float, float],
) -> list[tuple[float, float]]:
    """Random non-overlapping (start, end) windows inside [t0, t1)."""
    if t1 <= t0 or rate_per_hour <= 0:
        return []
    expected = rate_per_hour * (t1 - t0) / 3600.0
    n = int(rng.poisson(expected))
    if n == 0:
        return []
    starts = np.sort(rng.uniform(t0 + 5.0, max(t0 + 5.0, t1 - 10.0), size=n))
    windows: list[tuple[float, float]] = []
    last_end = -np.inf
    for s in starts:
        if s < last_end + 2.0:
            continue
        d = float(rng.uniform(duration_s[0], duration_s[1]))
        e = min(float(s) + d, t1 - 1.0)
        if e > s:
            windows.append((float(s), e))
            last_end = e
    return windows
