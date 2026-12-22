# Copyright 2026 CarVach
# SPDX-License-Identifier: Apache-2.0
"""Build the benchmark task files from the dataset. Deterministic.

    python make_tasks.py DATASET_DIR

Writes DATASET_DIR/benchmark/:

* splits.csv        subset, vehicle_id, faults, split (train/test, by vehicle, stratified)
* task1_labels.csv  subset, vehicle_id, day, split, one 0/1 column per fault type
* task2_faults.csv  subset, fault_id, vehicle_id, fault_type, start_time, first_dtc_time, split

Only the two fleet subsets are used. A vehicle-day is positive for a fault type
when that fault started on or before the end of that UTC day, so the onset day
(partly degraded signals, usually no DTC yet) counts as positive.
"""

from __future__ import annotations

import sys
from pathlib import Path

import numpy as np
import polars as pl

SUBSETS = ["fleet-4w-city", "fleet-2w-delivery"]
FAULT_TYPES = ["lv_battery_decline", "brake_pad_wear", "cell_imbalance", "sensor_dropout"]
TEST_SHARE = 0.3
SEED = 0


def splits(root: Path) -> pl.DataFrame:
    rows = []
    rng = np.random.default_rng(SEED)
    for sub in SUBSETS:
        vehicles = pl.scan_parquet(root / sub / "signals.parquet").select("vehicle_id").unique().collect()
        labels = pl.read_csv(root / sub / "labels.csv")
        faults = labels.group_by("vehicle_id").agg(pl.col("fault_type").sort().str.join("+").alias("faults"))
        v = (
            vehicles.join(faults, on="vehicle_id", how="left")
            .with_columns(pl.col("faults").fill_null("healthy"))
            .sort("vehicle_id")
        )
        # Stratify on the first fault type (or healthy) so each type has test vehicles.
        v = v.with_columns(pl.col("faults").str.split("+").list.first().alias("stratum"))
        for _, group in v.group_by("stratum", maintain_order=True):
            ids = group["vehicle_id"].to_list()
            n_test = max(1, round(len(ids) * TEST_SHARE))
            test = set(rng.choice(ids, size=n_test, replace=False).tolist())
            for vid, f in zip(ids, group["faults"].to_list(), strict=True):
                rows.append((sub, vid, f, "test" if vid in test else "train"))
    return pl.DataFrame(rows, schema=["subset", "vehicle_id", "faults", "split"], orient="row").sort(
        "subset", "vehicle_id"
    )


def task1(root: Path, split: pl.DataFrame) -> pl.DataFrame:
    frames = []
    for sub in SUBSETS:
        days = (
            pl.scan_parquet(root / sub / "signals.parquet")
            .filter(pl.col("mode") == "drive")
            .select("vehicle_id", pl.col("timestamp").dt.date().alias("day"))
            .unique()
            .collect()
        )
        labels = pl.read_csv(root / sub / "labels.csv", try_parse_dates=True)
        df = days.with_columns(pl.lit(sub).alias("subset"))
        for ft in FAULT_TYPES:
            start = (
                labels.filter(pl.col("fault_type") == ft)
                .group_by("vehicle_id")
                .agg(pl.col("start_time").min().dt.date().alias("_start"))
            )
            df = (
                df.join(start, on="vehicle_id", how="left")
                .with_columns((pl.col("_start") <= pl.col("day")).fill_null(False).cast(pl.Int8).alias(ft))
                .drop("_start")
            )
        frames.append(df)
    out = pl.concat(frames).join(split.select("subset", "vehicle_id", "split"), on=["subset", "vehicle_id"])
    return out.select("subset", "vehicle_id", "day", "split", *FAULT_TYPES).sort("subset", "vehicle_id", "day")


def task2(root: Path, split: pl.DataFrame) -> pl.DataFrame:
    frames = []
    for sub in SUBSETS:
        labels = pl.read_csv(root / sub / "labels.csv", try_parse_dates=True)
        events = pl.read_csv(root / sub / "fault_events.csv", try_parse_dates=True)
        dtc = (
            events.filter(pl.col("kind") == "dtc")
            .group_by("fault_id")
            .agg(pl.col("start_time").min().alias("first_dtc_time"))
        )
        frames.append(
            labels.join(dtc, on="fault_id", how="left").select(
                pl.lit(sub).alias("subset"), "fault_id", "vehicle_id", "fault_type", "start_time", "first_dtc_time"
            )
        )
    out = pl.concat(frames).join(split.select("subset", "vehicle_id", "split"), on=["subset", "vehicle_id"])
    return out.sort("subset", "fault_id")


def main() -> None:
    if len(sys.argv) != 2:
        sys.exit(__doc__)
    root = Path(sys.argv[1])
    out = root / "benchmark"
    out.mkdir(exist_ok=True)
    s = splits(root)
    s.write_csv(out / "splits.csv")
    t1 = task1(root, s)
    t1.write_csv(out / "task1_labels.csv")
    t2 = task2(root, s)
    t2.with_columns(pl.col("start_time", "first_dtc_time").dt.to_string("%Y-%m-%dT%H:%M:%S%.6fZ")).write_csv(
        out / "task2_faults.csv"
    )
    print(f"splits: {s.height} vehicles, {s.filter(pl.col('split') == 'test').height} in test")
    print(f"task 1: {t1.height} vehicle-days; task 2: {t2.height} faults")


if __name__ == "__main__":
    main()
