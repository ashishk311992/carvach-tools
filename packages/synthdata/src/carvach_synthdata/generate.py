# Copyright 2026 CarVach
# SPDX-License-Identifier: Apache-2.0
"""Run a scenario and write every requested output plus ground truth and a manifest."""

from __future__ import annotations

import datetime as dt
import hashlib
import json
import shutil
from collections import defaultdict
from pathlib import Path
from typing import Any

import numpy as np
import polars as pl

from carvach_synthdata import __version__
from carvach_synthdata.canmap import VSS_NAMES, demo_dbc_path
from carvach_synthdata.dtc import CATALOGUE
from carvach_synthdata.hulog import segment_records
from carvach_synthdata.physics import SIGNAL_COLUMNS
from carvach_synthdata.scenario import Scenario
from carvach_synthdata.simulate import FleetRun, Segment, simulate_fleet
from carvach_synthdata.writers.can import load_db, merge_blocks, render_segment, write_asc, write_candump
from carvach_synthdata.writers.dlt import write_dlt

# Decimal places kept per column in the tables, so files stay compact and readable.
ROUNDING = {
    "speed_kph": 2,
    "accel_pedal_pct": 1,
    "brake_pedal_pct": 1,
    "motor_torque_nm": 1,
    "motor_speed_rpm": 0,
    "motor_temp_c": 1,
    "pack_voltage_v": 2,
    "pack_current_a": 2,
    "soc_pct": 3,
    "cell_voltage_min_v": 4,
    "cell_voltage_max_v": 4,
    "cell_temp_avg_c": 2,
    "cell_temp_max_c": 2,
    "lv_battery_v": 3,
    "dcdc_active": 0,
    "odometer_km": 3,
    "ambient_temp_c": 1,
}


def iso(t: float) -> str:
    return dt.datetime.fromtimestamp(t, tz=dt.UTC).strftime("%Y-%m-%dT%H:%M:%S.%fZ")


def signals_frame(run: FleetRun) -> pl.DataFrame:
    parts = []
    for seg in run.segments:
        sig = seg.signals
        n = len(sig["t"])
        cols: dict[str, Any] = {
            "timestamp": (np.round(sig["t"] * 1e6)).astype("int64"),
            "vehicle_id": [seg.vehicle_id] * n,
            "segment_id": [seg.segment_id] * n,
            "mode": [seg.mode] * n,
            "trip_kind": [seg.trip_kind] * n,
        }
        for c in SIGNAL_COLUMNS:
            cols[c] = np.round(sig[c].astype(float), ROUNDING.get(c, 3))
        parts.append(pl.DataFrame(cols))
    if not parts:
        return pl.DataFrame()
    df = pl.concat(parts)
    df = df.with_columns(pl.from_epoch("timestamp", time_unit="us").dt.replace_time_zone("UTC"))
    df = df.with_columns(pl.col("dcdc_active").cast(pl.Int8, strict=False))
    return df.sort(["vehicle_id", "timestamp"])


def labels_frame(run: FleetRun) -> pl.DataFrame:
    first_symptom: dict[str, float] = {}
    for ep in run.episodes:
        first_symptom.setdefault(ep.fault_id, ep.start_time)
    logged = set(run.logged_vehicles)
    rows = [
        {
            "fault_id": f.fault_id,
            "vehicle_id": f.vehicle_id,
            "fault_type": f.type,
            "start_time": iso(f.start_time),
            "first_symptom_time": iso(first_symptom[f.fault_id]) if f.fault_id in first_symptom else "",
            "observable": f.fault_id in first_symptom,
            "in_logs": f.vehicle_id in logged,
            "params": json.dumps(f.params, sort_keys=True),
        }
        for f in run.faults
    ]
    schema = {
        "fault_id": pl.String,
        "vehicle_id": pl.String,
        "fault_type": pl.String,
        "start_time": pl.String,
        "first_symptom_time": pl.String,
        "observable": pl.Boolean,
        "in_logs": pl.Boolean,
        "params": pl.String,
    }
    return pl.DataFrame(rows, schema=schema)


def episodes_frame(run: FleetRun) -> pl.DataFrame:
    rows = [
        {
            "fault_id": e.fault_id,
            "vehicle_id": e.vehicle_id,
            "fault_type": e.type,
            "kind": e.kind,
            "start_time": iso(e.start_time),
            "end_time": iso(e.end_time),
            "detail": e.detail,
        }
        for e in run.episodes
    ]
    schema = {
        k: pl.String for k in ("fault_id", "vehicle_id", "fault_type", "kind", "start_time", "end_time", "detail")
    }
    return pl.DataFrame(rows, schema=schema)


def dtc_frame(run: FleetRun) -> pl.DataFrame:
    rows = [
        {
            "vehicle_id": s.vehicle_id,
            "time": iso(t),
            "code": code,
            "description": CATALOGUE[code],
            "segment_id": s.segment_id,
        }
        for s in run.segments
        for t, code in s.dtcs
    ]
    schema = {k: pl.String for k in ("vehicle_id", "time", "code", "description", "segment_id")}
    return pl.DataFrame(rows, schema=schema).sort(["time", "vehicle_id"])


def _local_day(run: FleetRun, t: float) -> str:
    local = t + run.scenario.utc_offset_hours * 3600.0
    return dt.datetime.fromtimestamp(local, tz=dt.UTC).strftime("%Y-%m-%d")


def _segment_rng(run: FleetRun, seg: Segment, salt: int) -> np.random.Generator:
    vidx = run.vehicle_ids.index(seg.vehicle_id)
    sidx = int(seg.segment_id[1:])
    return np.random.default_rng([run.seed, salt, vidx, sidx])


def generate(scenario: Scenario, seed: int, out_dir: Path) -> dict[str, Any]:
    """Simulate and write outputs. Returns the manifest that is also written to disk."""
    out_dir.mkdir(parents=True, exist_ok=True)
    run = simulate_fleet(scenario, seed)
    formats = set(scenario.formats)
    written: list[Path] = []

    (out_dir / "scenario.yaml").write_text(scenario.to_yaml(), encoding="utf-8")
    written.append(out_dir / "scenario.yaml")

    labels_frame(run).write_csv(out_dir / "labels.csv")
    episodes_frame(run).write_csv(out_dir / "fault_events.csv")
    dtc_frame(run).write_csv(out_dir / "dtc_events.csv")
    written += [out_dir / "labels.csv", out_dir / "fault_events.csv", out_dir / "dtc_events.csv"]

    signals = signals_frame(run)
    if "parquet" in formats:
        signals.write_parquet(out_dir / "signals.parquet", compression="zstd", statistics=False)
        written.append(out_dir / "signals.parquet")
    if "csv" in formats:
        signals.with_columns(pl.col("timestamp").dt.strftime("%Y-%m-%dT%H:%M:%S%.6fZ")).write_csv(
            out_dir / "signals.csv"
        )
        written.append(out_dir / "signals.csv")
    if "vss" in formats:
        written += _write_vss(signals, out_dir / "vss")

    logged = set(run.logged_vehicles)
    by_vehicle_day: dict[tuple[str, str], list[Segment]] = defaultdict(list)
    for seg in run.segments:
        if seg.mode == "drive" and seg.vehicle_id in logged:
            by_vehicle_day[(seg.vehicle_id, _local_day(run, seg.start))].append(seg)

    if formats & {"candump", "asc"} and by_vehicle_day:
        db = load_db(str(demo_dbc_path()))
        can_dir = out_dir / "can"
        can_dir.mkdir(exist_ok=True)
        shutil.copyfile(demo_dbc_path(), out_dir / "demo.dbc")
        written.append(out_dir / "demo.dbc")
        for (vid, day), segs in sorted(by_vehicle_day.items()):
            blocks = []
            for seg in segs:
                blocks += render_segment(db, seg, _segment_rng(run, seg, 1))
            times, ids, payloads = merge_blocks(blocks)
            if "candump" in formats:
                p = can_dir / f"{vid}_{day}.log"
                with open(p, "w", encoding="ascii", newline="\n") as fh:
                    write_candump(fh, times, ids, payloads)
                written.append(p)
            if "asc" in formats:
                p = can_dir / f"{vid}_{day}.asc"
                with open(p, "w", encoding="ascii", newline="\n") as fh:
                    write_asc(fh, times, ids, payloads)
                written.append(p)

    if "dlt" in formats and by_vehicle_day:
        dlt_dir = out_dir / "dlt"
        dlt_dir.mkdir(exist_ok=True)
        for (vid, day), segs in sorted(by_vehicle_day.items()):
            records = []
            for seg in segs:
                records += segment_records(seg, _segment_rng(run, seg, 2))
            p = dlt_dir / f"{vid}_{day}.dlt"
            with open(p, "wb") as fh:
                write_dlt(fh, records)
            written.append(p)

    manifest = {
        "generator": "carvach-synthdata",
        "generator_version": __version__,
        "scenario": scenario.name,
        "scenario_fingerprint": scenario.fingerprint(),
        "seed": seed,
        "vehicles": scenario.vehicles,
        "days": scenario.days,
        "run_start": iso(run.run_start),
        "logged_vehicles": run.logged_vehicles,
        "synthetic": True,
        "notice": "Synthetic data generated by carvach-synthdata. It does not describe any real vehicle.",
        "files": [
            {"path": p.relative_to(out_dir).as_posix(), "bytes": p.stat().st_size, "sha256": _sha256(p)}
            for p in sorted(set(written))
        ],
        "counts": {
            "signal_rows": signals.height,
            "segments": len(run.segments),
            "faults": len(run.faults),
            "fault_events": len(run.episodes),
        },
    }
    (out_dir / "manifest.json").write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8")
    return manifest


def _write_vss(signals: pl.DataFrame, folder: Path) -> list[Path]:
    folder.mkdir(exist_ok=True)
    out = []
    cols = [c for c in VSS_NAMES if c in signals.columns]
    for (vid,), part in signals.partition_by("vehicle_id", as_dict=True, maintain_order=True).items():
        p = folder / f"{vid}.jsonl"
        sel = part.select(
            pl.col("timestamp").dt.strftime("%Y-%m-%dT%H:%M:%S%.6fZ").alias("timestamp"),
            *[pl.col(c).alias(VSS_NAMES[c]) for c in cols],
        )
        sel.write_ndjson(p)
        out.append(p)
    return out


def _sha256(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()
