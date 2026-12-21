# Copyright 2026 CarVach
# SPDX-License-Identifier: Apache-2.0
"""Fixtures. All test data is synthetic: generated here with carvach-synthdata or written inline."""

from __future__ import annotations

import datetime as dt
from pathlib import Path
from typing import Any

import polars as pl
import pytest
import yaml

from carvach_log_analyser.ingest import ingest
from carvach_log_analyser.schema import BASE_SCHEMA, write_events
from carvach_synthdata.generate import generate
from carvach_synthdata.scenario import Scenario, template_text


def scenario(faults: list[dict], vehicles: int = 2, **extra: object) -> Scenario:
    raw = yaml.safe_load(template_text("city-ev"))
    raw["fleet"] = {"vehicles": vehicles, "days": 1}
    raw["outputs"] = {"formats": ["candump", "dlt"], "log_vehicles": vehicles}
    raw["faults"] = faults
    raw.update(extra)
    return Scenario.from_dict(raw)


FAULTY = [
    {"type": "can_loss", "vehicles": ["V0001"], "params": {"episodes_per_hour": 12}},
    {"type": "hu_app_crash", "vehicles": ["V0001"], "params": {"episodes_per_hour": 4}},
    {"type": "sensor_dropout", "vehicles": ["V0002"], "params": {"episodes_per_hour": 12}},
    {"type": "lv_battery_decline", "vehicles": ["V0002"], "params": {"days_to_symptom": 0.05}},
]


@pytest.fixture(scope="session")
def faulty_run(tmp_path_factory: pytest.TempPathFactory) -> Path:
    out = tmp_path_factory.mktemp("faulty") / "data"
    generate(scenario(FAULTY), seed=11, out_dir=out)
    return out


@pytest.fixture(scope="session")
def healthy_run(tmp_path_factory: pytest.TempPathFactory) -> Path:
    out = tmp_path_factory.mktemp("healthy") / "data"
    generate(scenario([]), seed=11, out_dir=out)
    return out


def _ingest_to(run: Path, out: Path) -> Path:
    res = ingest([run / "can", run / "dlt"], [run / "demo.dbc"])
    write_events(res.events, out, res.meta)
    return out


@pytest.fixture(scope="session")
def faulty_events(faulty_run: Path, tmp_path_factory: pytest.TempPathFactory) -> Path:
    return _ingest_to(faulty_run, tmp_path_factory.mktemp("ev") / "faulty.parquet")


@pytest.fixture(scope="session")
def healthy_events(healthy_run: Path, tmp_path_factory: pytest.TempPathFactory) -> Path:
    return _ingest_to(healthy_run, tmp_path_factory.mktemp("ev") / "healthy.parquet")


T0 = dt.datetime(2027, 1, 4, 8, 0, tzinfo=dt.UTC)


def _log_events(rows: list[tuple[float, str, str, str]]) -> pl.DataFrame:
    return pl.DataFrame(
        {
            "ts": [T0 + dt.timedelta(seconds=t) for t, *_ in rows],
            "source_file": ["hu.log"] * len(rows),
            "record": list(range(1, len(rows) + 1)),
            "source_type": ["text"] * len(rows),
            "ecu": [""] * len(rows),
            "app": [a for _, a, _, _ in rows],
            "context": [""] * len(rows),
            "level": [lv for _, _, lv, _ in rows],
            "message": [m for *_, m in rows],
            "can_id": [None] * len(rows),
        },
        schema=BASE_SCHEMA,
    )


def _can_events(
    ids_periods: dict[int, float], duration: float, gaps: list[tuple[float, float, int | None]]
) -> pl.DataFrame:
    rows = []
    for fid, period in ids_periods.items():
        t = 0.0
        while t < duration:
            if not any(g0 <= t <= g1 and (gid is None or gid == fid) for g0, g1, gid in gaps):
                rows.append((t, fid))
            t += period
    rows.sort()
    return pl.DataFrame(
        {
            "ts": [T0 + dt.timedelta(seconds=t) for t, _ in rows],
            "source_file": ["bus.log"] * len(rows),
            "record": list(range(1, len(rows) + 1)),
            "source_type": ["can"] * len(rows),
            "ecu": ["can0"] * len(rows),
            "app": [f"MSG_{fid:X}" for _, fid in rows],
            "context": [f"0x{fid:X}" for _, fid in rows],
            "level": ["data"] * len(rows),
            "message": [""] * len(rows),
            "can_id": [fid for _, fid in rows],
        },
        schema=BASE_SCHEMA,
    )


@pytest.fixture
def log_events() -> Any:
    return _log_events


@pytest.fixture
def can_events() -> Any:
    return _can_events
