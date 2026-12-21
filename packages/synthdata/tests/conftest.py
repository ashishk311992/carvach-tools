# Copyright 2026 CarVach
# SPDX-License-Identifier: Apache-2.0
from __future__ import annotations

from pathlib import Path

import pytest
import yaml

from carvach_synthdata.generate import generate
from carvach_synthdata.scenario import Scenario, template_text


def small_scenario(**overrides: object) -> Scenario:
    raw = yaml.safe_load(template_text("city-ev"))
    raw["fleet"] = {"vehicles": 2, "days": 1}
    raw["outputs"] = {"formats": ["parquet", "csv", "vss", "candump", "asc", "dlt"], "log_vehicles": 2}
    raw["faults"] = [
        {"type": "can_loss", "vehicles": ["V0001"], "params": {"episodes_per_hour": 20}},
        {"type": "hu_app_crash", "vehicles": ["V0001"], "params": {"episodes_per_hour": 6}},
        {"type": "sensor_dropout", "vehicles": ["V0002"], "params": {"episodes_per_hour": 20}},
        {"type": "lv_battery_decline", "vehicles": ["V0002"], "params": {"days_to_symptom": 0.05}},
    ]
    raw.update(overrides)
    return Scenario.from_dict(raw)


@pytest.fixture(scope="session")
def make_scenario() -> object:
    return small_scenario


@pytest.fixture(scope="session")
def small_run(tmp_path_factory: pytest.TempPathFactory) -> Path:
    out = tmp_path_factory.mktemp("synth") / "run"
    generate(small_scenario(), seed=7, out_dir=out)
    return out
