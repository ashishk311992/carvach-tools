# Copyright 2026 CarVach
# SPDX-License-Identifier: Apache-2.0
"""Score predictions for the two benchmark tasks on the test split.

    python score.py DATASET_DIR --task1 preds.csv
    python score.py DATASET_DIR --task2 alarms.csv

Task 1 predictions: subset, vehicle_id, day, fault_type, score (0..1; >= 0.5 means "present").
Task 2 alarms: subset, vehicle_id, fault_type, alarm_time (UTC ISO time of the first alarm;
one row per vehicle and fault type that raised an alarm).

Rules: use signals.parquet only (not labels, fault_events or dtc_events) as model input,
and fit only on the train split. For task 2 an alarm may use only data up to alarm_time.
"""

from __future__ import annotations

import argparse
from pathlib import Path

import numpy as np
import polars as pl

FAULT_TYPES = ["lv_battery_decline", "brake_pad_wear", "cell_imbalance", "sensor_dropout"]
TYPES_BY_SUBSET = {
    "fleet-4w-city": FAULT_TYPES,
    "fleet-2w-delivery": ["lv_battery_decline", "brake_pad_wear", "cell_imbalance"],
}


def auroc(y: np.ndarray, s: np.ndarray) -> float:
    """Area under the ROC curve via the rank (Mann-Whitney) formula, ties averaged."""
    pos, neg = int(y.sum()), int(len(y) - y.sum())
    if pos == 0 or neg == 0:
        return float("nan")
    order = s.argsort(kind="mergesort")
    ranks = np.empty(len(s))
    sorted_s = s[order]
    i = 0
    while i < len(s):
        j = i
        while j + 1 < len(s) and sorted_s[j + 1] == sorted_s[i]:
            j += 1
        ranks[order[i : j + 1]] = (i + j) / 2 + 1
        i = j + 1
    return float((ranks[y == 1].sum() - pos * (pos + 1) / 2) / (pos * neg))


def f1(y: np.ndarray, p: np.ndarray) -> float:
    tp = int(((p == 1) & (y == 1)).sum())
    fp = int(((p == 1) & (y == 0)).sum())
    fn = int(((p == 0) & (y == 1)).sum())
    return 2 * tp / (2 * tp + fp + fn) if tp else 0.0


def score_task1(preds: pl.DataFrame, labels: pl.DataFrame) -> pl.DataFrame:
    """Per fault type: AUROC, F1 at 0.5, and recall on onset days. Last row is the macro mean."""
    test = labels.filter(pl.col("split") == "test").with_columns(pl.col("day").cast(pl.Date))
    preds = preds.with_columns(pl.col("day").cast(pl.Date))
    rows = []
    for ft in FAULT_TYPES:
        subs = [s for s, types in TYPES_BY_SUBSET.items() if ft in types]
        t = test.filter(pl.col("subset").is_in(subs)).select("subset", "vehicle_id", "day", pl.col(ft).alias("y"))
        p = preds.filter(pl.col("fault_type") == ft).select("subset", "vehicle_id", "day", "score")
        j = t.join(p, on=["subset", "vehicle_id", "day"], how="left").with_columns(pl.col("score").fill_null(0.0))
        onset = (
            j.filter(pl.col("y") == 1)
            .group_by("subset", "vehicle_id")
            .agg(pl.col("day").min())
            .with_columns(pl.lit(True).alias("onset"))
        )
        j = j.join(onset, on=["subset", "vehicle_id", "day"], how="left").with_columns(pl.col("onset").fill_null(False))
        y = j["y"].to_numpy()
        s = j["score"].to_numpy()
        o = j.filter(pl.col("onset"))
        rows.append(
            {
                "fault_type": ft,
                "auroc": auroc(y, s),
                "f1": f1(y, (s >= 0.5).astype(int)),
                "onset_recall": float((o["score"] >= 0.5).mean()) if o.height else float("nan"),
                "positives": int(y.sum()),
            }
        )
    df = pl.DataFrame(rows)
    macro = df.select(
        pl.lit("macro").alias("fault_type"),
        pl.col("auroc").mean(),
        pl.col("f1").mean(),
        pl.col("onset_recall").mean(),
        pl.col("positives").sum(),
    )
    return pl.concat([df, macro])


def score_task2(alarms: pl.DataFrame, faults: pl.DataFrame, splits: pl.DataFrame) -> pl.DataFrame:
    """Early-warning results: share of test faults alarmed before their first DTC, median and
    minimum lead time in hours, and the false-alarm rate over test vehicle/fault-type pairs
    that never had that fault (an alarm before a fault starts also counts as false)."""
    alarms = alarms.with_columns(pl.col("alarm_time").str.to_datetime(time_zone="UTC", time_unit="us", strict=False))
    faults = faults.filter(pl.col("split") == "test").with_columns(
        pl.col("start_time", "first_dtc_time").str.to_datetime(time_zone="UTC", time_unit="us")
    )
    j = faults.join(alarms, on=["subset", "vehicle_id", "fault_type"], how="left").with_columns(
        (
            pl.col("alarm_time").is_not_null()
            & (pl.col("alarm_time") >= pl.col("start_time"))
            & (pl.col("alarm_time") < pl.col("first_dtc_time"))
        ).alias("early"),
        ((pl.col("first_dtc_time") - pl.col("alarm_time")).dt.total_seconds() / 3600).alias("lead_h"),
        (pl.col("alarm_time") < pl.col("start_time")).fill_null(False).alias("too_soon"),
    )
    early = j.filter(pl.col("early"))
    # Pairs without the fault: every test vehicle x applicable type, minus its own faults.
    test_vehicles = splits.filter(pl.col("split") == "test").select("subset", "vehicle_id")
    pairs = pl.concat(
        [
            test_vehicles.filter(pl.col("subset") == sub).join(pl.DataFrame({"fault_type": types}), how="cross")
            for sub, types in TYPES_BY_SUBSET.items()
        ]
    )
    negatives = pairs.join(
        faults.select("subset", "vehicle_id", "fault_type"), on=["subset", "vehicle_id", "fault_type"], how="anti"
    )
    false_alarms = negatives.join(alarms, on=["subset", "vehicle_id", "fault_type"], how="inner").height + int(
        j["too_soon"].sum()
    )
    return pl.DataFrame(
        {
            "test_faults": [faults.height],
            "caught_before_dtc": [early.height],
            "early_rate": [early.height / faults.height],
            "median_lead_h": [float(early["lead_h"].median()) if early.height else float("nan")],
            "min_lead_h": [float(early["lead_h"].min()) if early.height else float("nan")],
            "false_alarms": [false_alarms],
            "false_alarm_rate": [false_alarms / max(1, negatives.height)],
        }
    )


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("dataset", type=Path)
    ap.add_argument("--task1", type=Path)
    ap.add_argument("--task2", type=Path)
    a = ap.parse_args()
    bench = a.dataset / "benchmark"
    pl.Config.set_tbl_hide_dataframe_shape(True)
    if a.task1:
        labels = pl.read_csv(bench / "task1_labels.csv", try_parse_dates=True)
        print(score_task1(pl.read_csv(a.task1, try_parse_dates=True), labels))
    if a.task2:
        print(
            score_task2(
                pl.read_csv(a.task2),
                pl.read_csv(bench / "task2_faults.csv"),
                pl.read_csv(bench / "splits.csv"),
            )
        )


if __name__ == "__main__":
    main()
