# Copyright 2026 CarVach
# SPDX-License-Identifier: Apache-2.0
"""Physics: turn a speed profile into consistent powertrain, battery and 12 V signals.

The models are deliberately simple and textbook-level (road-load equation,
open-circuit-voltage plus series-resistance battery, lumped thermal mass). They
exist to keep signals mutually consistent, not to predict a real vehicle:
state of charge falls when current flows out, wheel speeds track vehicle speed,
cells warm under load and cool towards ambient.
"""

from __future__ import annotations

import math
from dataclasses import dataclass, field

import numpy as np

from carvach_synthdata.vehicles import VehicleParams

G = 9.81
AIR_DENSITY = 1.2
KEY_ON_S = 4.0  # seconds before the DC-DC converter takes over the 12 V bus

# Generic NMC open-circuit voltage curve (per cell).
_OCV_SOC = np.array([0, 5, 10, 20, 30, 40, 50, 60, 70, 80, 90, 100], dtype=float)
_OCV_V = np.array([3.00, 3.35, 3.45, 3.55, 3.62, 3.68, 3.74, 3.81, 3.89, 3.98, 4.08, 4.18])

SIGNAL_COLUMNS = (
    "speed_kph",
    "wheel_speed_fl_kph",
    "wheel_speed_fr_kph",
    "wheel_speed_rl_kph",
    "wheel_speed_rr_kph",
    "accel_pedal_pct",
    "brake_pedal_pct",
    "motor_torque_nm",
    "motor_speed_rpm",
    "motor_temp_c",
    "pack_voltage_v",
    "pack_current_a",
    "soc_pct",
    "cell_voltage_min_v",
    "cell_voltage_max_v",
    "cell_temp_avg_c",
    "cell_temp_max_c",
    "lv_battery_v",
    "dcdc_active",
    "odometer_km",
    "ambient_temp_c",
)


def ocv(soc_pct: np.ndarray | float) -> np.ndarray:
    return np.interp(np.clip(soc_pct, 0, 100), _OCV_SOC, _OCV_V)


@dataclass
class VehicleState:
    """State carried between trips and charging sessions of one vehicle."""

    soc_pct: float
    odometer_km: float
    cell_temp_c: float
    motor_temp_c: float
    last_time: float  # epoch seconds of the last sample
    tyre_factors: tuple[float, float, float, float]
    lv_rest_v: float = 12.65
    brake_effectiveness: float = 1.0
    imbalance_v: float = 0.008
    extra: dict[str, float] = field(default_factory=dict)

    def rest(self, until: float, ambient_c: float, vehicle: VehicleParams) -> None:
        """Let temperatures relax towards ambient while parked."""
        gap = max(0.0, until - self.last_time)
        tau_cell = vehicle.battery_heat_capacity_j_per_k / max(vehicle.battery_cooling_w_per_k, 1e-6)
        self.cell_temp_c = ambient_c + (self.cell_temp_c - ambient_c) * math.exp(-gap / tau_cell)
        self.motor_temp_c = ambient_c + (self.motor_temp_c - ambient_c) * math.exp(-gap / 1800.0)
        self.last_time = until


@dataclass
class FaultEffects:
    """Per-trip fault inputs, worked out by the simulator before physics runs."""

    lv_rest_v: float = 12.65
    brake_effectiveness: float = 1.0
    imbalance_v: float = 0.008


def ambient_at(t_local_hours: np.ndarray | float, mean_c: float, swing_c: float) -> np.ndarray:
    """Daily temperature curve peaking mid-afternoon (15:00 local)."""
    return mean_c + 0.5 * swing_c * np.cos((np.asarray(t_local_hours) - 15.0) / 24.0 * 2 * np.pi)


def _thermal(
    heat_w: np.ndarray,
    ambient: np.ndarray,
    t0: float,
    capacity: float,
    passive: float,
    active: float,
    dt: float,
) -> np.ndarray:
    out = np.empty_like(heat_w)
    temp = t0
    for i in range(len(heat_w)):
        cooling = passive + (active if temp > 35.0 else 0.0)
        temp += dt * (heat_w[i] - cooling * (temp - ambient[i])) / capacity
        out[i] = temp
    return out


def _battery(
    power_w: np.ndarray, soc0: float, v: VehicleParams, dt: float
) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """Return (current A, pack voltage V, SoC %) for a battery power demand (W, + = discharge)."""
    ns, r, ah = v.cells_series, v.pack_resistance_ohm, v.cell_capacity_ah
    # Pass 1: estimate SoC trajectory with OCV-only current.
    voc0 = ns * ocv(soc0)
    i_est = power_w / voc0
    soc_est = soc0 - np.cumsum(i_est) * dt / 3600.0 / ah * 100.0
    # Pass 2: solve P = (Voc - I R) I for I using the estimated OCV.
    voc = ns * ocv(soc_est)
    disc = np.maximum(voc**2 - 4.0 * r * power_w, 0.0)
    current = (voc - np.sqrt(disc)) / (2.0 * r)
    soc = np.clip(soc0 - np.cumsum(current) * dt / 3600.0 / ah * 100.0, 0.0, 100.0)
    voltage = ns * ocv(soc) - current * r
    return current, voltage, soc


def simulate_drive(
    speed_kph: np.ndarray,
    t0: float,
    ambient_c: np.ndarray,
    vehicle: VehicleParams,
    state: VehicleState,
    effects: FaultEffects,
    rng: np.random.Generator,
    dt: float = 1.0,
) -> dict[str, np.ndarray]:
    """Simulate one drive cycle. Updates ``state`` in place and returns signal arrays."""
    n = len(speed_kph)
    t = t0 + np.arange(n) * dt
    v = speed_kph / 3.6
    accel = np.gradient(v, dt) if n > 1 else np.zeros(n)
    m = vehicle.mass_kg

    f_aero = 0.5 * AIR_DENSITY * vehicle.drag_area_m2 * v**2
    f_roll = vehicle.rolling_resistance * m * G * (v > 0.05)
    f_total = 1.05 * m * accel + f_aero + f_roll
    p_wheel = f_total * v

    regen_cap = vehicle.max_regen_kw * 1000.0 * np.clip(v / (12 / 3.6), 0.0, 1.0)
    p_regen_wheel = np.where(p_wheel < 0, np.maximum(p_wheel, -regen_cap), 0.0)
    p_motor_mech = np.where(p_wheel > 0, np.minimum(p_wheel, vehicle.motor_peak_power_kw * 1000), 0.0)
    p_elec = p_motor_mech / 0.9 + p_regen_wheel * 0.85

    aux = vehicle.aux_base_kw + vehicle.hvac_kw_per_deg * np.maximum(ambient_c - 24.0, 0.0)
    p_batt = p_elec + aux * 1000.0
    current, voltage, soc = _battery(p_batt, state.soc_pct, vehicle, dt)
    current = current + rng.normal(0, 0.3, n)

    v_safe = np.maximum(v, 0.5)
    f_motor = np.where(p_wheel > 0, p_motor_mech / v_safe, p_regen_wheel / v_safe)
    torque = np.clip(
        f_motor * vehicle.wheel_radius_m / vehicle.gear_ratio,
        -vehicle.motor_peak_torque_nm,
        vehicle.motor_peak_torque_nm,
    )
    torque = np.where(v > 0.05, torque, 0.0)
    motor_rpm = v / vehicle.wheel_radius_m * vehicle.gear_ratio * 60.0 / (2 * np.pi)

    accel_pedal = np.where(
        torque > 0, np.clip(torque / vehicle.motor_peak_torque_nm * 100.0 + rng.normal(0, 1.0, n), 0, 100), 0.0
    )
    decel_g = np.maximum(-accel, 0.0) / G
    braking = accel < -0.3
    brake_pedal = np.where(
        braking,
        np.clip(decel_g / (0.8 * effects.brake_effectiveness) * 100.0 + rng.normal(0, 0.8, n), 0, 100),
        0.0,
    )
    # Holding the vehicle at standstill.
    brake_pedal = np.where((v < 0.05) & (np.arange(n) * dt > KEY_ON_S), np.maximum(brake_pedal, 12.0), brake_pedal)

    heat = current**2 * vehicle.pack_resistance_ohm
    cell_temp = _thermal(
        heat,
        ambient_c,
        state.cell_temp_c,
        vehicle.battery_heat_capacity_j_per_k,
        vehicle.battery_cooling_w_per_k,
        vehicle.active_cooling_w_per_k,
        dt,
    )
    motor_loss = (torque / vehicle.motor_peak_torque_nm) ** 2 * 0.04 * vehicle.motor_peak_power_kw * 1000
    motor_temp = _thermal(motor_loss, ambient_c, state.motor_temp_c, 2.0e4, 40.0, 0.0, dt)

    cell_avg_v = voltage / vehicle.cells_series
    spread = 0.004 + 0.00002 * np.abs(current)
    weak_sag = (effects.imbalance_v - 0.008) * 0.004 * np.abs(current)
    cell_min = cell_avg_v - spread * 0.5 - effects.imbalance_v * 0.8 - weak_sag
    cell_max = cell_avg_v + spread * 0.5 + effects.imbalance_v * 0.2

    key_on = np.arange(n) * dt < KEY_ON_S
    lv = np.where(
        key_on,
        effects.lv_rest_v - 0.30 + rng.normal(0, 0.02, n),
        14.05 + rng.normal(0, 0.03, n),
    )

    odo = state.odometer_km + np.cumsum(v * dt) / 1000.0
    wheels = [
        np.clip(speed_kph * (1 + f) + rng.normal(0, 0.05, n), 0, None) * (speed_kph > 0.01) for f in state.tyre_factors
    ]

    state.soc_pct = float(soc[-1])
    state.odometer_km = float(odo[-1])
    state.cell_temp_c = float(cell_temp[-1])
    state.motor_temp_c = float(motor_temp[-1])
    state.last_time = float(t[-1])

    return {
        "t": t,
        "speed_kph": speed_kph.astype(float),
        "wheel_speed_fl_kph": wheels[0],
        "wheel_speed_fr_kph": wheels[1],
        "wheel_speed_rl_kph": wheels[2],
        "wheel_speed_rr_kph": wheels[3],
        "accel_pedal_pct": accel_pedal,
        "brake_pedal_pct": brake_pedal,
        "motor_torque_nm": torque,
        "motor_speed_rpm": motor_rpm,
        "motor_temp_c": motor_temp,
        "pack_voltage_v": voltage,
        "pack_current_a": current,
        "soc_pct": soc,
        "cell_voltage_min_v": cell_min,
        "cell_voltage_max_v": cell_max,
        "cell_temp_avg_c": cell_temp,
        "cell_temp_max_c": cell_temp + 0.8 + 0.004 * np.abs(current),
        "lv_battery_v": lv,
        "dcdc_active": (~key_on).astype(float),
        "odometer_km": odo,
        "ambient_temp_c": ambient_c.astype(float),
    }


def simulate_charge(
    t0: float,
    power_kw: float,
    target_soc: float,
    max_duration_s: float,
    ambient_fn: object,
    vehicle: VehicleParams,
    state: VehicleState,
    effects: FaultEffects,
    rng: np.random.Generator,
    period_s: float = 10.0,
    fast: bool = False,
) -> dict[str, np.ndarray]:
    """Simulate a charging session at constant power with a taper near full."""
    ns, r, ah = vehicle.cells_series, vehicle.pack_resistance_ohm, vehicle.cell_capacity_ah
    times: list[float] = []
    rows: list[tuple[float, ...]] = []
    soc, temp = state.soc_pct, state.cell_temp_c
    t = t0
    taper_start = 80.0 if fast else 92.0
    while soc < target_soc and t - t0 < max_duration_s:
        amb = float(ambient_fn(t))  # type: ignore[operator]
        p = power_kw * 1000.0
        if soc > taper_start:
            p *= max(0.15, (100.0 - soc) / (100.0 - taper_start))
        voc = ns * float(ocv(soc))
        i = -(math.sqrt(voc**2 + 4 * r * p) - voc) / (2 * r)  # negative = charging
        volt = voc - i * r
        soc = min(100.0, soc - i * period_s / 3600.0 / ah * 100.0)
        cooling = vehicle.battery_cooling_w_per_k + (vehicle.active_cooling_w_per_k if temp > 35 else 0.0)
        temp += period_s * (i**2 * r - cooling * (temp - amb)) / vehicle.battery_heat_capacity_j_per_k
        times.append(t)
        rows.append((volt, i + rng.normal(0, 0.2), soc, temp, amb))
        t += period_s
    if not rows:
        return {}
    arr = np.array(rows)
    n = len(times)
    volt, cur, socs, temps, ambs = arr.T
    cell_avg = volt / ns
    zeros = np.zeros(n)
    state.soc_pct = float(socs[-1])
    state.cell_temp_c = float(temps[-1])
    state.last_time = float(times[-1])
    return {
        "t": np.array(times),
        "speed_kph": zeros,
        "wheel_speed_fl_kph": zeros,
        "wheel_speed_fr_kph": zeros,
        "wheel_speed_rl_kph": zeros,
        "wheel_speed_rr_kph": zeros,
        "accel_pedal_pct": zeros,
        "brake_pedal_pct": zeros,
        "motor_torque_nm": zeros,
        "motor_speed_rpm": zeros,
        "motor_temp_c": np.full(n, state.motor_temp_c),
        "pack_voltage_v": volt,
        "pack_current_a": cur,
        "soc_pct": socs,
        "cell_voltage_min_v": cell_avg - 0.003 - effects.imbalance_v * 0.8,
        "cell_voltage_max_v": cell_avg + 0.003 + effects.imbalance_v * 0.2,
        "cell_temp_avg_c": temps,
        "cell_temp_max_c": temps + 0.8 + 0.004 * np.abs(cur),
        "lv_battery_v": 13.9 + rng.normal(0, 0.03, n),
        "dcdc_active": np.ones(n),
        "odometer_km": np.full(n, state.odometer_km),
        "ambient_temp_c": ambs,
    }
