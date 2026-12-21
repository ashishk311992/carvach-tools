# Copyright 2026 CarVach
# SPDX-License-Identifier: Apache-2.0
"""Scenario files: the YAML that, with a seed, fully determines a run."""

from __future__ import annotations

import datetime as dt
import hashlib
import json
from dataclasses import asdict, dataclass, field
from importlib import resources
from pathlib import Path
from typing import Any

import yaml

from carvach_synthdata.faults import FAULT_TYPES
from carvach_synthdata.vehicles import VehicleParams, resolve_vehicle

TRIP_KINDS = ("city", "highway", "traffic_jam")
OUTPUT_FORMATS = ("parquet", "csv", "vss", "candump", "asc", "dlt")


class ScenarioError(ValueError):
    """Raised when a scenario file is invalid."""


@dataclass
class FaultSpec:
    """One fault to inject: which type, on which vehicles, from when."""

    type: str
    vehicles: int | list[str] = 1  # a count (picked by the seed) or explicit vehicle ids
    start_day: float | list[float] = 0.0  # day index, or [low, high] range picked by the seed
    params: dict[str, Any] = field(default_factory=dict)


@dataclass
class Scenario:
    name: str
    description: str = ""
    start_date: dt.date = dt.date(2027, 1, 4)
    utc_offset_hours: float = 5.5
    vehicle_preset: str = "ev-4w"
    vehicle_overrides: dict[str, Any] = field(default_factory=dict)
    vehicles: int = 5
    days: int = 2
    ambient_mean_c: float = 31.0
    ambient_daily_swing_c: float = 8.0
    trips_per_day: tuple[int, int] = (2, 3)
    trip_mix: dict[str, float] = field(default_factory=lambda: {"city": 0.7, "highway": 0.15, "traffic_jam": 0.15})
    start_soc_pct: tuple[float, float] = (60.0, 95.0)
    home_charge_kw: float = 3.3
    fast_charge_kw: float = 30.0
    charge_below_soc_pct: float = 45.0
    drive_sample_hz: float = 1.0
    charge_sample_period_s: float = 10.0
    log_vehicles: int = 2
    formats: tuple[str, ...] = OUTPUT_FORMATS
    faults: list[FaultSpec] = field(default_factory=list)

    @property
    def vehicle(self) -> VehicleParams:
        return resolve_vehicle(self.vehicle_preset, self.vehicle_overrides)

    # ------------------------------------------------------------------ io
    def to_dict(self) -> dict[str, Any]:
        return {
            "name": self.name,
            "description": self.description,
            "start_date": self.start_date.isoformat(),
            "utc_offset_hours": self.utc_offset_hours,
            "vehicle": {"preset": self.vehicle_preset, "overrides": dict(self.vehicle_overrides)},
            "fleet": {"vehicles": self.vehicles, "days": self.days},
            "climate": {
                "ambient_mean_c": self.ambient_mean_c,
                "ambient_daily_swing_c": self.ambient_daily_swing_c,
            },
            "driving": {
                "trips_per_day": list(self.trips_per_day),
                "mix": dict(self.trip_mix),
                "start_soc_pct": list(self.start_soc_pct),
            },
            "charging": {
                "home_kw": self.home_charge_kw,
                "fast_kw": self.fast_charge_kw,
                "charge_below_soc_pct": self.charge_below_soc_pct,
            },
            "sampling": {
                "drive_hz": self.drive_sample_hz,
                "charge_period_s": self.charge_sample_period_s,
            },
            "outputs": {"formats": list(self.formats), "log_vehicles": self.log_vehicles},
            "faults": [asdict(f) for f in self.faults],
        }

    def to_yaml(self) -> str:
        return yaml.safe_dump(self.to_dict(), sort_keys=False)

    def fingerprint(self) -> str:
        """Stable hash of the resolved scenario, recorded in the run manifest."""
        blob = json.dumps(self.to_dict(), sort_keys=True).encode()
        return hashlib.sha256(blob).hexdigest()[:16]

    @classmethod
    def from_dict(cls, raw: dict[str, Any]) -> Scenario:
        if not isinstance(raw, dict):
            raise ScenarioError("scenario must be a mapping")
        known = {
            "name",
            "description",
            "start_date",
            "utc_offset_hours",
            "vehicle",
            "fleet",
            "climate",
            "driving",
            "charging",
            "sampling",
            "outputs",
            "faults",
        }
        unknown = set(raw) - known
        if unknown:
            raise ScenarioError(f"unknown top-level key(s): {sorted(unknown)}")
        if "name" not in raw:
            raise ScenarioError("scenario needs a 'name'")

        def sect(key: str) -> dict[str, Any]:
            value = raw.get(key) or {}
            if not isinstance(value, dict):
                raise ScenarioError(f"'{key}' must be a mapping")
            return value

        vehicle, fleet, climate = sect("vehicle"), sect("fleet"), sect("climate")
        driving, charging, sampling, outputs = (sect("driving"), sect("charging"), sect("sampling"), sect("outputs"))
        start = raw.get("start_date", "2027-01-04")
        start_date = start if isinstance(start, dt.date) else dt.date.fromisoformat(str(start))

        faults: list[FaultSpec] = []
        for i, f in enumerate(raw.get("faults") or []):
            if not isinstance(f, dict) or "type" not in f:
                raise ScenarioError(f"fault #{i} needs a 'type'")
            extra = set(f) - {"type", "vehicles", "start_day", "params"}
            if extra:
                raise ScenarioError(f"fault #{i}: unknown key(s) {sorted(extra)}")
            faults.append(
                FaultSpec(
                    type=str(f["type"]),
                    vehicles=f.get("vehicles", 1),
                    start_day=f.get("start_day", 0.0),
                    params=dict(f.get("params") or {}),
                )
            )

        sc = cls(
            name=str(raw["name"]),
            description=str(raw.get("description", "")),
            start_date=start_date,
            utc_offset_hours=float(raw.get("utc_offset_hours", 5.5)),
            vehicle_preset=str(vehicle.get("preset", "ev-4w")),
            vehicle_overrides=dict(vehicle.get("overrides") or {}),
            vehicles=int(fleet.get("vehicles", 5)),
            days=int(fleet.get("days", 2)),
            ambient_mean_c=float(climate.get("ambient_mean_c", 31.0)),
            ambient_daily_swing_c=float(climate.get("ambient_daily_swing_c", 8.0)),
            trips_per_day=_pair(driving.get("trips_per_day", (2, 3)), int),
            trip_mix={str(k): float(v) for k, v in (driving.get("mix") or {}).items()}
            or {"city": 0.7, "highway": 0.15, "traffic_jam": 0.15},
            start_soc_pct=_pair(driving.get("start_soc_pct", (60.0, 95.0)), float),
            home_charge_kw=float(charging.get("home_kw", 3.3)),
            fast_charge_kw=float(charging.get("fast_kw", 30.0)),
            charge_below_soc_pct=float(charging.get("charge_below_soc_pct", 45.0)),
            drive_sample_hz=float(sampling.get("drive_hz", 1.0)),
            charge_sample_period_s=float(sampling.get("charge_period_s", 10.0)),
            log_vehicles=int(outputs.get("log_vehicles", 2)),
            formats=tuple(outputs.get("formats", OUTPUT_FORMATS)),
            faults=faults,
        )
        sc.validate()
        return sc

    def validate(self) -> None:
        try:
            self.vehicle  # noqa: B018 - resolves presets and overrides
        except ValueError as exc:
            raise ScenarioError(str(exc)) from exc
        if self.vehicles < 1 or self.vehicles > 100_000:
            raise ScenarioError("fleet.vehicles must be between 1 and 100000")
        if self.days < 1 or self.days > 3660:
            raise ScenarioError("fleet.days must be between 1 and 3660")
        lo, hi = self.trips_per_day
        if lo < 0 or hi < lo or hi > 4:
            raise ScenarioError("driving.trips_per_day must be [low, high] with 0 <= low <= high <= 4")
        bad = set(self.trip_mix) - set(TRIP_KINDS)
        if bad:
            raise ScenarioError(f"driving.mix has unknown trip kind(s) {sorted(bad)}; use {TRIP_KINDS}")
        if sum(self.trip_mix.values()) <= 0 or any(v < 0 for v in self.trip_mix.values()):
            raise ScenarioError("driving.mix weights must be non-negative and not all zero")
        if not 0 < self.drive_sample_hz <= 10:
            raise ScenarioError("sampling.drive_hz must be in (0, 10]")
        if self.charge_sample_period_s <= 0:
            raise ScenarioError("sampling.charge_period_s must be positive")
        bad_fmt = set(self.formats) - set(OUTPUT_FORMATS)
        if bad_fmt:
            raise ScenarioError(f"unknown output format(s) {sorted(bad_fmt)}; use {OUTPUT_FORMATS}")
        for f in self.faults:
            if f.type not in FAULT_TYPES:
                raise ScenarioError(f"unknown fault type {f.type!r}; choose from {sorted(FAULT_TYPES)}")
            if isinstance(f.vehicles, int) and f.vehicles < 0:
                raise ScenarioError("fault vehicles count must be >= 0")
            if isinstance(f.vehicles, list):
                known = {f"V{i + 1:04d}" for i in range(self.vehicles)}
                missing = sorted(set(map(str, f.vehicles)) - known)
                if missing:
                    raise ScenarioError(
                        f"fault {f.type}: vehicle id(s) {missing} not in this fleet of {self.vehicles} "
                        f"(V0001..V{self.vehicles:04d}); raise fleet.vehicles or edit the fault"
                    )


def _pair(value: Any, typ: type) -> Any:
    if isinstance(value, (int, float)):
        return (typ(value), typ(value))
    if not isinstance(value, (list, tuple)) or len(value) != 2:
        raise ScenarioError(f"expected a number or a [low, high] pair, got {value!r}")
    return (typ(value[0]), typ(value[1]))


def load_scenario(path: str | Path) -> Scenario:
    with open(path, encoding="utf-8") as fh:
        raw = yaml.safe_load(fh)
    return Scenario.from_dict(raw)


def list_templates() -> list[str]:
    folder = resources.files("carvach_synthdata") / "data" / "scenarios"
    return sorted(p.name.removesuffix(".yaml") for p in folder.iterdir() if p.name.endswith(".yaml"))


def template_text(name: str) -> str:
    """Return the YAML text of a built-in scenario template."""
    if name not in list_templates():
        raise ScenarioError(f"unknown template {name!r}; choose from {list_templates()}")
    path = resources.files("carvach_synthdata") / "data" / "scenarios" / f"{name}.yaml"
    return path.read_text(encoding="utf-8")
