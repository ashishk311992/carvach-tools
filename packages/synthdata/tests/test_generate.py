# Copyright 2026 CarVach
# SPDX-License-Identifier: Apache-2.0
from __future__ import annotations

import itertools
import json
from pathlib import Path
from typing import Any

import can
import polars as pl

from carvach_synthdata.generate import generate
from carvach_synthdata.validate import validate_dataset


def test_outputs_exist(small_run: Path) -> None:
    for name in (
        "manifest.json",
        "scenario.yaml",
        "labels.csv",
        "fault_events.csv",
        "dtc_events.csv",
        "signals.parquet",
        "signals.csv",
        "demo.dbc",
    ):
        assert (small_run / name).exists(), name
    assert list((small_run / "can").glob("*.log")) and list((small_run / "can").glob("*.asc"))
    assert list((small_run / "dlt").glob("*.dlt")) and list((small_run / "vss").glob("*.jsonl"))
    manifest = json.loads((small_run / "manifest.json").read_text())
    assert manifest["synthetic"] is True and manifest["seed"] == 7


def test_validate_passes(small_run: Path) -> None:
    checks = validate_dataset(small_run)
    failed = [c for c in checks if not c.passed]
    assert not failed, failed
    assert len(checks) > 8


def test_validate_detects_tampering(small_run: Path, tmp_path: Path) -> None:
    import shutil

    copy = tmp_path / "copy"
    shutil.copytree(small_run, copy)
    with open(copy / "labels.csv", "a") as fh:
        fh.write("\n")
    assert not validate_dataset(copy)[0].passed
    assert not validate_dataset(tmp_path)[0].passed  # no manifest


def test_labels_and_episodes(small_run: Path) -> None:
    labels = pl.read_csv(small_run / "labels.csv")
    assert set(labels["fault_type"]) == {"can_loss", "hu_app_crash", "sensor_dropout", "lv_battery_decline"}
    assert labels["observable"].all() and labels["in_logs"].all()
    events = pl.read_csv(small_run / "fault_events.csv")
    assert {"can_gap", "crash", "dropout", "dtc", "warning"} <= set(events["kind"])
    dtcs = pl.read_csv(small_run / "dtc_events.csv")
    assert {"P0562", "C1A20"} <= set(dtcs["code"])


def test_can_gaps_really_missing(small_run: Path) -> None:
    events = pl.read_csv(small_run / "fault_events.csv").filter(pl.col("kind") == "can_gap")
    ev = events.row(0, named=True)
    t0 = pl.Series([ev["start_time"]]).str.to_datetime().dt.epoch("us")[0] / 1e6
    t1 = pl.Series([ev["end_time"]]).str.to_datetime().dt.epoch("us")[0] / 1e6
    target = ev["detail"]
    log = next((small_run / "can").glob("V0001_*.log"))
    hits = 0
    for msg in can.LogReader(str(log)):
        if t0 + 0.01 < msg.timestamp < t1 - 0.01 and (target == "bus" or msg.arbitration_id == int(target, 16)):
            hits += 1
    assert hits == 0


def test_python_can_reads_outputs(small_run: Path) -> None:
    for path in itertools.chain((small_run / "can").glob("*.log"), (small_run / "can").glob("*.asc")):
        frames = list(itertools.islice(can.LogReader(str(path)), 20))
        assert len(frames) == 20


def test_deterministic(small_run: Path, tmp_path: Path, make_scenario: Any) -> None:
    again = tmp_path / "again"
    generate(make_scenario(), seed=7, out_dir=again)
    a = {f["path"]: f["sha256"] for f in json.loads((small_run / "manifest.json").read_text())["files"]}
    b = {f["path"]: f["sha256"] for f in json.loads((again / "manifest.json").read_text())["files"]}
    assert a.keys() == b.keys()
    text_files = [p for p in a if not p.endswith(".parquet")]
    assert all(a[p] == b[p] for p in text_files)
    assert pl.read_parquet(small_run / "signals.parquet").equals(pl.read_parquet(again / "signals.parquet"))


def test_different_seed_differs(small_run: Path, tmp_path: Path, make_scenario: Any) -> None:
    other = tmp_path / "other"
    generate(make_scenario(outputs={"formats": ["parquet"], "log_vehicles": 0}), seed=8, out_dir=other)
    assert not pl.read_parquet(small_run / "signals.parquet").equals(pl.read_parquet(other / "signals.parquet"))


def test_vss_names(small_run: Path) -> None:
    first = json.loads(next((small_run / "vss").glob("*.jsonl")).read_text().splitlines()[0])
    assert "Vehicle.Speed" in first and "Vehicle.Powertrain.TractionBattery.StateOfCharge.Current" in first
