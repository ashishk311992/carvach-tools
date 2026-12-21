# Copyright 2026 CarVach
# SPDX-License-Identifier: Apache-2.0
from __future__ import annotations

from pathlib import Path

import yaml
from typer.testing import CliRunner

from carvach_synthdata import __version__
from carvach_synthdata.cli import app

runner = CliRunner()


def test_version_and_lists() -> None:
    assert __version__ in runner.invoke(app, ["--version"]).output
    assert "city-ev" in runner.invoke(app, ["templates"]).output
    assert "can_loss" in runner.invoke(app, ["faults"]).output


def test_new_scenario_generate_validate(tmp_path: Path) -> None:
    sc = tmp_path / "sc.yaml"
    res = runner.invoke(app, ["new-scenario", "two-wheeler-fleet", "--out", str(sc)])
    assert res.exit_code == 0, res.output
    assert runner.invoke(app, ["new-scenario", "two-wheeler-fleet", "--out", str(sc)]).exit_code != 0
    out = tmp_path / "data"
    res = runner.invoke(
        app,
        [
            "generate",
            str(sc),
            "--out",
            str(out),
            "--seed",
            "1",
            "--vehicles",
            "2",
            "--days",
            "1",
            "--formats",
            "parquet,candump,dlt",
            "--log-vehicles",
            "1",
        ],
    )
    assert res.exit_code == 0, res.output
    assert (out / "signals.parquet").exists() and not (out / "signals.csv").exists()
    res = runner.invoke(app, ["validate", str(out)])
    assert res.exit_code == 0, res.output
    assert "PASS" in res.output
    assert runner.invoke(app, ["validate", str(out), "--json"]).exit_code == 0


def test_bad_scenario_exit_code(tmp_path: Path) -> None:
    sc = tmp_path / "bad.yaml"
    sc.write_text(yaml.safe_dump({"name": "x", "fleet": {"vehicles": 1}}))
    res = runner.invoke(app, ["generate", str(sc), "--out", str(tmp_path / "o"), "--formats", "xlsx"])
    assert res.exit_code == 2


def test_explicit_vehicle_outside_fleet(tmp_path: Path) -> None:
    sc = tmp_path / "sc.yaml"
    runner.invoke(app, ["new-scenario", "city-ev", "--out", str(sc)])
    res = runner.invoke(app, ["generate", str(sc), "--out", str(tmp_path / "o"), "--vehicles", "1"])
    assert res.exit_code == 2 and "not in this fleet" in res.output


def test_unknown_template(tmp_path: Path) -> None:
    assert runner.invoke(app, ["new-scenario", "nope", "--out", str(tmp_path / "x.yaml")]).exit_code != 0
