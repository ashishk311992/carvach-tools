# Copyright 2026 CarVach
# SPDX-License-Identifier: Apache-2.0
from __future__ import annotations

import numpy as np
import pytest

from carvach_synthdata.drive import plan_trip_starts, speed_profile
from carvach_synthdata.physics import FaultEffects, VehicleState, ocv, simulate_charge, simulate_drive
from carvach_synthdata.vehicles import PRESETS


def _state() -> VehicleState:
    return VehicleState(
        soc_pct=80.0,
        odometer_km=1000.0,
        cell_temp_c=30.0,
        motor_temp_c=30.0,
        last_time=0.0,
        tyre_factors=(0.0, 0.0, 0.0, 0.0),
    )


def test_ocv_is_monotonic() -> None:
    soc = np.linspace(0, 100, 101)
    assert np.all(np.diff(ocv(soc)) > 0)


@pytest.mark.parametrize("preset", sorted(PRESETS))
@pytest.mark.parametrize("kind", ["city", "highway", "traffic_jam"])
def test_speed_profiles_start_and_end_at_rest(preset: str, kind: str) -> None:
    v = speed_profile(kind, 1200, PRESETS[preset], np.random.default_rng(1))
    assert v[0] == 0 and v[-1] == 0 and v.min() >= 0
    assert v.max() <= PRESETS[preset].highway_speed_kph[1] * 1.3


def test_drive_is_physically_consistent() -> None:
    rng = np.random.default_rng(3)
    veh = PRESETS["ev-4w"]
    speed = speed_profile("city", 1800, veh, rng)
    state = _state()
    sig = simulate_drive(speed, 0.0, np.full(len(speed), 32.0), veh, state, FaultEffects(), rng)
    assert sig["soc_pct"][-1] < sig["soc_pct"][0]
    assert state.soc_pct == pytest.approx(sig["soc_pct"][-1])
    assert np.all(np.diff(sig["odometer_km"]) >= 0)
    assert np.median(np.abs(sig["wheel_speed_fl_kph"] - sig["speed_kph"])) < 0.5
    assert sig["cell_temp_avg_c"][-1] > sig["cell_temp_avg_c"][0]
    assert (sig["lv_battery_v"][:4] < 13).all() and (sig["lv_battery_v"][10:] > 13.5).all()
    # Regenerative braking makes current negative somewhere in a stop-start trip.
    assert sig["pack_current_a"].min() < 0


def test_brake_wear_needs_more_pedal() -> None:
    veh = PRESETS["ev-4w"]
    speed = speed_profile("city", 900, veh, np.random.default_rng(5))
    amb = np.full(len(speed), 30.0)
    healthy = simulate_drive(speed, 0, amb, veh, _state(), FaultEffects(), np.random.default_rng(9))
    worn = simulate_drive(speed, 0, amb, veh, _state(), FaultEffects(brake_effectiveness=0.6), np.random.default_rng(9))
    braking = (healthy["brake_pedal_pct"] > 0) & (healthy["speed_kph"] > 1.0)
    assert braking.sum() > 10
    assert worn["brake_pedal_pct"][braking].mean() > healthy["brake_pedal_pct"][braking].mean() * 1.3


def test_charging_raises_soc_and_stops_at_target() -> None:
    veh = PRESETS["ev-4w"]
    state = _state()
    state.soc_pct = 30.0
    sig = simulate_charge(
        0.0, 30.0, 80.0, 7200.0, lambda t: 30.0, veh, state, FaultEffects(), np.random.default_rng(1), fast=True
    )
    assert sig["soc_pct"][0] > 30.0 and sig["soc_pct"][-1] >= 80.0 - 1.0
    assert (sig["pack_current_a"] < 0).all()


def test_trip_starts_sorted() -> None:
    starts = plan_trip_starts(np.random.default_rng(0), 4)
    assert starts == sorted(starts) and len(starts) == 4
    assert plan_trip_starts(np.random.default_rng(0), 0) == []
