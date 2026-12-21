# Copyright 2026 CarVach
# SPDX-License-Identifier: Apache-2.0
"""Vehicle parameter presets.

The numbers are plausible round figures for generic electric vehicles in each
class. They are not taken from any real model and are meant to be overridden.
"""

from __future__ import annotations

from dataclasses import asdict, dataclass, fields, replace
from typing import Any


@dataclass(frozen=True)
class VehicleParams:
    """Physical parameters of one simulated EV."""

    vehicle_class: str  # "4w", "3w" or "2w"
    mass_kg: float
    drag_area_m2: float  # Cd * frontal area
    rolling_resistance: float
    wheel_radius_m: float
    gear_ratio: float
    motor_peak_torque_nm: float
    motor_peak_power_kw: float
    max_regen_kw: float
    battery_kwh: float
    cells_series: int
    pack_resistance_ohm: float
    aux_base_kw: float
    hvac_kw_per_deg: float  # extra load per degC of ambient above 24 degC
    battery_heat_capacity_j_per_k: float
    battery_cooling_w_per_k: float  # passive heat loss to ambient
    active_cooling_w_per_k: float  # extra cooling once cells exceed 35 degC
    city_speed_kph: tuple[float, float]
    highway_speed_kph: tuple[float, float]
    max_accel_mps2: float

    @property
    def cell_capacity_ah(self) -> float:
        """Capacity of one series element, assuming 3.7 V nominal per cell."""
        return self.battery_kwh * 1000.0 / (self.cells_series * 3.7)

    def to_dict(self) -> dict[str, Any]:
        d = asdict(self)
        d["city_speed_kph"] = list(self.city_speed_kph)
        d["highway_speed_kph"] = list(self.highway_speed_kph)
        return d


PRESETS: dict[str, VehicleParams] = {
    "ev-4w": VehicleParams(
        vehicle_class="4w",
        mass_kg=1550.0,
        drag_area_m2=0.75,
        rolling_resistance=0.011,
        wheel_radius_m=0.31,
        gear_ratio=9.0,
        motor_peak_torque_nm=250.0,
        motor_peak_power_kw=100.0,
        max_regen_kw=40.0,
        battery_kwh=40.0,
        cells_series=96,
        pack_resistance_ohm=0.08,
        aux_base_kw=0.4,
        hvac_kw_per_deg=0.12,
        battery_heat_capacity_j_per_k=3.0e5,
        battery_cooling_w_per_k=30.0,
        active_cooling_w_per_k=300.0,
        city_speed_kph=(15.0, 50.0),
        highway_speed_kph=(60.0, 100.0),
        max_accel_mps2=1.6,
    ),
    "ev-3w": VehicleParams(
        vehicle_class="3w",
        mass_kg=700.0,
        drag_area_m2=1.2,
        rolling_resistance=0.015,
        wheel_radius_m=0.25,
        gear_ratio=10.0,
        motor_peak_torque_nm=60.0,
        motor_peak_power_kw=10.0,
        max_regen_kw=2.0,
        battery_kwh=8.0,
        cells_series=14,
        pack_resistance_ohm=0.03,
        aux_base_kw=0.08,
        hvac_kw_per_deg=0.0,
        battery_heat_capacity_j_per_k=6.0e4,
        battery_cooling_w_per_k=8.0,
        active_cooling_w_per_k=0.0,
        city_speed_kph=(12.0, 35.0),
        highway_speed_kph=(38.0, 50.0),
        max_accel_mps2=1.2,
    ),
    "ev-2w": VehicleParams(
        vehicle_class="2w",
        mass_kg=180.0,
        drag_area_m2=0.6,
        rolling_resistance=0.015,
        wheel_radius_m=0.27,
        gear_ratio=7.0,
        motor_peak_torque_nm=40.0,
        motor_peak_power_kw=6.0,
        max_regen_kw=1.0,
        battery_kwh=3.5,
        cells_series=20,
        pack_resistance_ohm=0.05,
        aux_base_kw=0.05,
        hvac_kw_per_deg=0.0,
        battery_heat_capacity_j_per_k=2.5e4,
        battery_cooling_w_per_k=5.0,
        active_cooling_w_per_k=0.0,
        city_speed_kph=(15.0, 40.0),
        highway_speed_kph=(50.0, 70.0),
        max_accel_mps2=2.0,
    ),
}


def resolve_vehicle(preset: str, overrides: dict[str, Any] | None = None) -> VehicleParams:
    """Return a preset with optional field overrides applied."""
    if preset not in PRESETS:
        raise ValueError(f"unknown vehicle preset {preset!r}; choose from {sorted(PRESETS)}")
    base = PRESETS[preset]
    if not overrides:
        return base
    valid = {f.name for f in fields(VehicleParams)}
    unknown = set(overrides) - valid
    if unknown:
        raise ValueError(f"unknown vehicle override(s): {sorted(unknown)}")
    cleaned: dict[str, Any] = {}
    for key, value in overrides.items():
        if key in ("city_speed_kph", "highway_speed_kph"):
            cleaned[key] = (float(value[0]), float(value[1]))
        elif key == "cells_series":
            cleaned[key] = int(value)
        elif key == "vehicle_class":
            cleaned[key] = str(value)
        else:
            cleaned[key] = float(value)
    return replace(base, **cleaned)
