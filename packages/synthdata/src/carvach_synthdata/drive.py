# Copyright 2026 CarVach
# SPDX-License-Identifier: Apache-2.0
"""Driving patterns: speed profiles for city, highway and traffic-jam trips.

Profiles are built from micro-trips (accelerate, cruise with smooth noise,
brake, stop), the usual way drive cycles are described. Parameters lean towards
Indian urban conditions: frequent stops, low average speed, long idles in jams.
"""

from __future__ import annotations

import numpy as np

from carvach_synthdata.vehicles import VehicleParams


def _smooth_noise(rng: np.random.Generator, n: int, window: int) -> np.ndarray:
    if n <= 0:
        return np.zeros(0)
    raw = rng.normal(0.0, 1.0, n + window)
    kernel = np.ones(window) / window
    smooth = np.convolve(raw, kernel, mode="valid")[:n]
    std = float(smooth.std()) or 1.0
    return smooth / std


def _micro_trip(
    rng: np.random.Generator,
    v_kph: float,
    cruise_s: float,
    stop_s: float,
    accel: float,
    decel: float,
    dt: float,
    noise_frac: float,
) -> np.ndarray:
    v = v_kph / 3.6
    n_up = max(1, round(v / accel / dt))
    n_cruise = max(1, round(cruise_s / dt))
    n_down = max(1, round(v / decel / dt))
    n_stop = max(0, round(stop_s / dt))
    up = np.linspace(0.0, v, n_up, endpoint=False)
    cruise = v * (1.0 + noise_frac * _smooth_noise(rng, n_cruise, max(2, int(8 / dt))))
    down = np.linspace(cruise[-1], 0.0, n_down)
    stop = np.zeros(n_stop)
    return np.concatenate([up, cruise, down, stop])


def speed_profile(
    kind: str,
    duration_s: float,
    vehicle: VehicleParams,
    rng: np.random.Generator,
    dt: float = 1.0,
) -> np.ndarray:
    """Vehicle speed in km/h, sampled every ``dt`` seconds, starting and ending at rest."""
    city_lo, city_hi = vehicle.city_speed_kph
    hw_lo, hw_hi = vehicle.highway_speed_kph
    accel_hi = vehicle.max_accel_mps2
    parts: list[np.ndarray] = [np.zeros(max(1, int(4 / dt)))]  # key-on, standstill
    total = lambda: sum(len(p) for p in parts) * dt  # noqa: E731

    def city_block(target_s: float, jam: bool = False) -> None:
        end = total() + target_s
        while total() < end:
            if jam:
                v = rng.uniform(5.0, min(18.0, city_hi))
                cruise, stop = rng.uniform(3, 15), rng.uniform(10, 120)
            else:
                v = rng.uniform(city_lo, city_hi)
                cruise, stop = rng.uniform(10, 90), rng.uniform(5, 45)
            parts.append(
                _micro_trip(
                    rng,
                    v,
                    cruise,
                    stop,
                    accel=rng.uniform(0.5, accel_hi),
                    decel=rng.uniform(0.8, 2.0),
                    dt=dt,
                    noise_frac=0.06,
                )
            )

    if kind == "city":
        city_block(duration_s)
    elif kind == "traffic_jam":
        city_block(duration_s * 0.2)
        city_block(duration_s * 0.6, jam=True)
        city_block(duration_s * 0.2)
    elif kind == "highway":
        city_block(min(480.0, duration_s * 0.15))
        end = total() + duration_s * 0.7
        while total() < end:
            v = rng.uniform(hw_lo, hw_hi)
            parts.append(
                _micro_trip(
                    rng,
                    v,
                    rng.uniform(300, 1200),
                    rng.uniform(0, 20),
                    accel=rng.uniform(0.4, accel_hi * 0.8),
                    decel=rng.uniform(0.6, 1.5),
                    dt=dt,
                    noise_frac=0.04,
                )
            )
        city_block(min(480.0, duration_s * 0.15))
    else:
        raise ValueError(f"unknown trip kind {kind!r}")
    parts.append(np.zeros(max(1, int(3 / dt))))  # standstill before key-off
    speed = np.clip(np.concatenate(parts), 0.0, None) * 3.6
    return np.round(speed, 3)


def trip_duration_s(kind: str, rng: np.random.Generator) -> float:
    lo, hi = {"city": (15, 55), "traffic_jam": (20, 70), "highway": (40, 110)}[kind]
    return float(rng.uniform(lo, hi) * 60.0)


# Local-time windows (hours) in which trips start.
TRIP_WINDOWS = ((7.5, 9.5), (12.0, 14.0), (17.5, 19.5), (20.5, 21.5))


def plan_trip_starts(rng: np.random.Generator, n_trips: int) -> list[float]:
    """Local start times (hours after midnight) for ``n_trips`` trips in one day."""
    if n_trips <= 0:
        return []
    picks = sorted(rng.choice(len(TRIP_WINDOWS), size=n_trips, replace=False))
    return [float(rng.uniform(*TRIP_WINDOWS[i])) for i in picks]
