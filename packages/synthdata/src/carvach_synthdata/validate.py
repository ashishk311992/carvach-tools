# Copyright 2026 CarVach
# SPDX-License-Identifier: Apache-2.0
"""Checks that a generated dataset is intact and physically consistent."""

from __future__ import annotations

import hashlib
import json
import struct
from dataclasses import dataclass
from pathlib import Path

import numpy as np
import polars as pl

from carvach_synthdata.canmap import CAN_SIGNALS, DTC_FRAME_ID


@dataclass
class Check:
    name: str
    passed: bool
    detail: str


def validate_dataset(folder: Path) -> list[Check]:
    checks: list[Check] = []
    manifest_path = folder / "manifest.json"
    if not manifest_path.exists():
        return [Check("manifest", False, "manifest.json not found; is this a cvsynth output folder?")]
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    checks.append(_check_files(folder, manifest))

    signals = None
    if (folder / "signals.parquet").exists():
        signals = pl.read_parquet(folder / "signals.parquet")
    elif (folder / "signals.csv").exists():
        signals = pl.read_csv(folder / "signals.csv", try_parse_dates=True)
    if signals is not None and signals.height:
        checks += _physics_checks(signals)

    checks.append(_check_labels(folder, manifest))
    for p in sorted((folder / "can").glob("*.log")) if (folder / "can").exists() else []:
        checks.append(_check_candump(p, folder / "demo.dbc"))
    for p in sorted((folder / "dlt").glob("*.dlt")) if (folder / "dlt").exists() else []:
        checks.append(_check_dlt(p))
    return checks


def _check_files(folder: Path, manifest: dict) -> Check:
    bad = []
    for f in manifest.get("files", []):
        p = folder / f["path"]
        if not p.exists():
            bad.append(f"missing {f['path']}")
        elif hashlib.sha256(p.read_bytes()).hexdigest() != f["sha256"]:
            bad.append(f"changed {f['path']}")
    n = len(manifest.get("files", []))
    return Check("files match manifest", not bad, "; ".join(bad[:5]) or f"{n} files intact")


def _physics_checks(df: pl.DataFrame) -> list[Check]:
    out: list[Check] = []
    drive = df.filter(pl.col("mode") == "drive")

    wheels = (
        drive.select(
            pl.col("speed_kph"),
            pl.mean_horizontal(
                "wheel_speed_fl_kph", "wheel_speed_fr_kph", "wheel_speed_rl_kph", "wheel_speed_rr_kph"
            ).alias("wheel_mean"),
        )
        .drop_nulls()
        .filter(pl.col("wheel_mean").is_not_nan() & pl.col("speed_kph").is_not_nan())
    )
    if wheels.height > 10:
        err = (wheels["speed_kph"] - wheels["wheel_mean"]).abs().median()
        err_f = float(err) if isinstance(err, (int, float)) else 0.0
        out.append(Check("wheel speed matches vehicle speed", err_f < 1.0, f"median |diff| {err_f:.3f} km/h"))

    # SoC must not rise while current flows out (positive = discharge), per vehicle and segment.
    soc = (
        df.sort(["vehicle_id", "timestamp"])
        .with_columns(pl.col("soc_pct").diff().over(["vehicle_id", "segment_id"]).alias("dsoc"))
        .filter(pl.col("pack_current_a") > 5.0)
        .drop_nulls("dsoc")
        .filter(pl.col("dsoc").is_not_nan())
    )
    if soc.height:
        wrong = soc.filter(pl.col("dsoc") > 1e-3).height
        frac = wrong / soc.height
        out.append(Check("SoC falls under discharge", frac < 0.01, f"{wrong} of {soc.height} samples rise"))

    # Charging raises SoC.
    charge = df.filter(pl.col("mode") == "charge")
    if charge.height:
        gains = charge.group_by(["vehicle_id", "segment_id"]).agg(
            (pl.col("soc_pct").last() - pl.col("soc_pct").first()).alias("gain")
        )
        neg = gains.filter(pl.col("gain") < 0).height
        out.append(Check("SoC rises while charging", neg == 0, f"{neg} of {gains.height} sessions lose charge"))

    # Cells warm under load: in drives with a meaningful mean current, the
    # temperature rise above ambient must not fall more than passive cooling allows.
    per_trip = drive.group_by(["vehicle_id", "segment_id"]).agg(
        pl.col("pack_current_a").abs().mean().alias("i_mean"),
        (pl.col("cell_temp_avg_c") - pl.col("ambient_temp_c")).first().alias("rise0"),
        (pl.col("cell_temp_avg_c") - pl.col("ambient_temp_c")).last().alias("rise1"),
        pl.col("cell_temp_avg_c").max().alias("tmax"),
        pl.col("cell_temp_avg_c").first().alias("t0"),
    )
    loaded = per_trip.filter(pl.col("i_mean") > per_trip["i_mean"].median())
    if loaded.height:
        ok = loaded.filter(pl.col("tmax") >= pl.col("t0") - 0.05).height
        out.append(
            Check("cells warm under load", ok == loaded.height, f"{ok} of {loaded.height} loaded drives warm up")
        )

    ranges = {
        "speed_kph": (0, 250),
        "soc_pct": (0, 100),
        "pack_voltage_v": (0, 1000),
        "lv_battery_v": (9, 16),
        "cell_voltage_min_v": (2.5, 4.3),
        "cell_voltage_max_v": (2.5, 4.3),
    }
    bad = []
    for col, (lo, hi) in ranges.items():
        s = df[col].drop_nulls().drop_nans()
        if s.len() and (float(s.min()) < lo or float(s.max()) > hi):  # type: ignore[arg-type]
            bad.append(f"{col} [{s.min()!s}, {s.max()!s}]")
    out.append(Check("signals within physical ranges", not bad, "; ".join(bad) or "all in range"))

    mono = (
        df.sort(["vehicle_id", "timestamp"])
        .with_columns(pl.col("odometer_km").diff().over("vehicle_id").alias("dodo"))
        .filter(pl.col("dodo") < -1e-6)
        .height
    )
    out.append(Check("odometer never decreases", mono == 0, f"{mono} decreasing steps"))
    return out


def _check_labels(folder: Path, manifest: dict) -> Check:
    p = folder / "labels.csv"
    if not p.exists():
        return Check("labels", False, "labels.csv missing")
    labels = pl.read_csv(p, schema_overrides={"params": pl.String})
    vehicles = {f"V{i + 1:04d}" for i in range(int(manifest["vehicles"]))}
    unknown = set(labels["vehicle_id"].to_list()) - vehicles if labels.height else set()
    return Check("labels reference known vehicles", not unknown, f"{labels.height} faults labelled")


def _check_candump(path: Path, dbc: Path) -> Check:
    import cantools

    known = set(CAN_SIGNALS) | {DTC_FRAME_ID}
    loaded = cantools.database.load_file(str(dbc)) if dbc.exists() else None
    db = loaded if isinstance(loaded, cantools.database.can.Database) else None
    n = 0
    bad_ids: set[int] = set()
    last_t = -np.inf
    order_ok = True
    with open(path, encoding="ascii") as fh:
        for line in fh:
            t_s, _, frame = line.split()
            fid_s, data_s = frame.split("#")
            fid = int(fid_s, 16)
            t = float(t_s.strip("()"))
            order_ok &= t >= last_t
            last_t = t
            if fid not in known:
                bad_ids.add(fid)
            elif db is not None and n % 97 == 0:
                db.decode_message(fid, bytes.fromhex(data_s))
            n += 1
    ok = not bad_ids and order_ok and n > 0
    detail = (
        f"{n} frames" + (f", unknown ids {sorted(bad_ids)}" if bad_ids else "") + ("" if order_ok else ", out of order")
    )
    return Check(f"CAN log {path.name}", ok, detail)


def _check_dlt(path: Path) -> Check:
    data = path.read_bytes()
    pos = n = 0
    while pos < len(data):
        if data[pos : pos + 4] != b"DLT\x01":
            return Check(f"DLT log {path.name}", False, f"bad storage header at byte {pos}")
        (length,) = struct.unpack(">H", data[pos + 18 : pos + 20])
        pos += 16 + length
        n += 1
    return Check(f"DLT log {path.name}", n > 0 and pos == len(data), f"{n} messages")
