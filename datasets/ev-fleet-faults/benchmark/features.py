# Copyright 2026 CarVach
# SPDX-License-Identifier: Apache-2.0
"""Per-drive and per-day features used by the benchmark baselines and the starter notebook.

Only signals.parquet is read. Each feature targets one fault family:

* key_on_v         first 12 V reading of a drive (lv_battery_decline)
* cell_spread_mv   95th percentile cell min-max spread under load, in mV (cell_imbalance)
* brake_effort     median brake pedal % per m/s^2 of deceleration (brake_pad_wear)
* dropout_frac     share of samples with a missing wheel speed (sensor_dropout)
"""

from __future__ import annotations

import polars as pl

WHEELS = ["wheel_speed_fl_kph", "wheel_speed_fr_kph", "wheel_speed_rl_kph", "wheel_speed_rr_kph"]
FEATURES = ["key_on_v", "cell_spread_mv", "brake_effort", "dropout_frac"]


def drive_features(signals: pl.DataFrame) -> pl.DataFrame:
    """One row per drive segment: vehicle_id, segment_id, start, end, day and the four features."""
    drives = signals.filter(pl.col("mode") == "drive").sort("vehicle_id", "timestamp")
    dt = pl.col("timestamp").diff().over("segment_id", "vehicle_id").dt.total_microseconds() / 1e6
    decel = (-(pl.col("speed_kph").diff().over("segment_id", "vehicle_id")) / 3.6) / dt
    missing = pl.any_horizontal([pl.col(w).is_nan() | pl.col(w).is_null() for w in WHEELS])
    drives = drives.with_columns(
        decel.alias("decel"),
        ((pl.col("cell_voltage_max_v") - pl.col("cell_voltage_min_v")) * 1000).alias("spread_mv"),
        missing.alias("missing"),
    )
    braking = (pl.col("decel") > 0.8) & (pl.col("brake_pedal_pct") > 5)
    loaded = pl.col("pack_current_a").abs() > 50
    return (
        drives.group_by("vehicle_id", "segment_id")
        .agg(
            pl.col("timestamp").min().alias("start"),
            pl.col("timestamp").max().alias("end"),
            pl.col("lv_battery_v").first().alias("key_on_v"),
            pl.col("spread_mv").filter(loaded).quantile(0.95).alias("cell_spread_mv"),
            (pl.col("brake_pedal_pct") / pl.col("decel")).filter(braking).median().alias("brake_effort"),
            pl.col("missing").mean().alias("dropout_frac"),
        )
        .with_columns(pl.col("start").dt.date().alias("day"))
        .sort("vehicle_id", "start")
    )


def daily_features(drives: pl.DataFrame) -> pl.DataFrame:
    """One row per vehicle and UTC day, aggregating the drives of that day (worst case per feature)."""
    return (
        drives.group_by("vehicle_id", "day")
        .agg(
            pl.col("key_on_v").min(),
            pl.col("cell_spread_mv").max(),
            pl.col("brake_effort").median(),
            pl.col("dropout_frac").max(),
        )
        .sort("vehicle_id", "day")
    )
