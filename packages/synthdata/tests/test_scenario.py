# Copyright 2026 CarVach
# SPDX-License-Identifier: Apache-2.0
from __future__ import annotations

import pytest
import yaml

from carvach_synthdata.scenario import Scenario, ScenarioError, list_templates, template_text
from carvach_synthdata.vehicles import PRESETS, resolve_vehicle


def test_templates_load_and_roundtrip() -> None:
    names = list_templates()
    assert {"city-ev", "highway-ev", "two-wheeler-fleet"} <= set(names)
    for name in names:
        sc = Scenario.from_dict(yaml.safe_load(template_text(name)))
        again = Scenario.from_dict(yaml.safe_load(sc.to_yaml()))
        assert again.to_dict() == sc.to_dict()
        assert again.fingerprint() == sc.fingerprint()


@pytest.mark.parametrize(
    ("patch", "message"),
    [
        ({"bogus": 1}, "unknown top-level"),
        ({"fleet": {"vehicles": 0}}, "fleet.vehicles"),
        ({"driving": {"mix": {"offroad": 1}}}, "unknown trip kind"),
        ({"faults": [{"type": "flux_capacitor"}]}, "unknown fault type"),
        ({"outputs": {"formats": ["xlsx"]}}, "unknown output format"),
        ({"vehicle": {"preset": "ev-9w"}}, "unknown vehicle preset"),
        ({"vehicle": {"preset": "ev-4w", "overrides": {"wings": 2}}}, "unknown vehicle override"),
    ],
)
def test_invalid_scenarios_are_rejected(patch: dict, message: str) -> None:
    raw = yaml.safe_load(template_text("city-ev"))
    raw.update(patch)
    with pytest.raises(ScenarioError, match=message):
        Scenario.from_dict(raw)


def test_name_required() -> None:
    with pytest.raises(ScenarioError, match="name"):
        Scenario.from_dict({"fleet": {"vehicles": 1}})


def test_unknown_template() -> None:
    with pytest.raises(ScenarioError):
        template_text("nope")


def test_vehicle_overrides() -> None:
    v = resolve_vehicle("ev-4w", {"battery_kwh": 60, "city_speed_kph": [10, 30], "cells_series": 108})
    assert v.battery_kwh == 60.0 and v.city_speed_kph == (10.0, 30.0) and v.cells_series == 108
    assert v.cell_capacity_ah == pytest.approx(60000 / (108 * 3.7))
    assert set(PRESETS) == {"ev-4w", "ev-3w", "ev-2w"}
