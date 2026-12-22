# Copyright 2026 CarVach
# SPDX-License-Identifier: Apache-2.0
"""Baselines for the benchmark. Writes predictions and prints the scores.

    pip install polars numpy scikit-learn
    python baseline.py DATASET_DIR [OUT_DIR]

* rules: one feature per fault type, thresholded just outside the range seen on
  healthy training days. Task 2 alarms after two consecutive drives beyond the
  threshold (one drive for wheel-speed dropouts, which never occur when healthy).
* gbm: scikit-learn HistGradientBoostingClassifier per fault type on the four daily
  features plus their change from the previous day (task 1 only).
"""

from __future__ import annotations

import sys
from pathlib import Path

import numpy as np
import polars as pl

sys.path.insert(0, str(Path(__file__).parent))
from features import FEATURES, daily_features, drive_features
from score import FAULT_TYPES, TYPES_BY_SUBSET, score_task1, score_task2

# fault type -> (feature, direction): +1 means high values are bad, -1 low values.
RULES = {
    "lv_battery_decline": ("key_on_v", -1),
    "brake_pad_wear": ("brake_effort", +1),
    "cell_imbalance": ("cell_spread_mv", +1),
    "sensor_dropout": ("dropout_frac", +1),
}
CONSECUTIVE = {"sensor_dropout": 1}


def load(root: Path) -> tuple[pl.DataFrame, pl.DataFrame]:
    drives, days = [], []
    for sub in TYPES_BY_SUBSET:
        d = drive_features(pl.read_parquet(root / sub / "signals.parquet")).with_columns(pl.lit(sub).alias("subset"))
        drives.append(d)
        days.append(daily_features(d).with_columns(pl.lit(sub).alias("subset")))
    labels = pl.read_csv(root / "benchmark" / "task1_labels.csv", try_parse_dates=True)
    daily = pl.concat(days).join(labels, on=["subset", "vehicle_id", "day"], how="inner")
    split = pl.read_csv(root / "benchmark" / "splits.csv").select("subset", "vehicle_id", "split")
    return pl.concat(drives).join(split, on=["subset", "vehicle_id"]), daily


def fit_rules(daily: pl.DataFrame) -> dict[str, tuple[float, float]]:
    """Threshold and scale per fault type from healthy (negative) training days."""
    out = {}
    for ft, (feat, sign) in RULES.items():
        subs = [s for s, t in TYPES_BY_SUBSET.items() if ft in t]
        neg = daily.filter(pl.col("split") == "train", pl.col("subset").is_in(subs), pl.col(ft) == 0)[feat].drop_nulls()
        q1, q3 = float(neg.quantile(0.25)), float(neg.quantile(0.75))
        scale = max(q3 - q1, 1e-3)
        edge = float(neg.max()) if sign > 0 else float(neg.min())
        out[ft] = (edge + sign * 0.5 * scale, scale)
    return out


def rule_score(x: pl.Expr, thr: float, scale: float, sign: int) -> pl.Expr:
    z = (x - thr) * sign / scale
    return (1 / (1 + (-z * 4).exp())).fill_null(0.0).fill_nan(0.0)


def rules_task1(daily: pl.DataFrame, rules: dict[str, tuple[float, float]]) -> pl.DataFrame:
    test = daily.filter(pl.col("split") == "test")
    return pl.concat(
        [
            test.select(
                "subset",
                "vehicle_id",
                "day",
                pl.lit(ft).alias("fault_type"),
                rule_score(pl.col(RULES[ft][0]), *rules[ft], RULES[ft][1]).alias("score"),
            )
            for ft in FAULT_TYPES
        ]
    )


def rules_task2(drives: pl.DataFrame, rules: dict[str, tuple[float, float]]) -> pl.DataFrame:
    rows = []
    test = drives.filter(pl.col("split") == "test").sort("subset", "vehicle_id", "start")
    for ft, (feat, sign) in RULES.items():
        thr, _ = rules[ft]
        need = CONSECUTIVE.get(ft, 2)
        subs = [s for s, t in TYPES_BY_SUBSET.items() if ft in t]
        beyond = ((pl.col(feat) - thr) * sign > 0).fill_null(False)
        d = test.filter(pl.col("subset").is_in(subs)).with_columns(beyond.alias("b"))
        d = d.with_columns(pl.col("b").cast(pl.Int32).rolling_sum(need).over("subset", "vehicle_id").alias("run"))
        first = d.filter(pl.col("run") >= need).group_by("subset", "vehicle_id").agg(pl.col("end").min().alias("t"))
        for sub, vid, t in first.iter_rows():
            rows.append((sub, vid, ft, t.strftime("%Y-%m-%dT%H:%M:%S.%fZ")))
    return pl.DataFrame(rows, schema=["subset", "vehicle_id", "fault_type", "alarm_time"], orient="row")


def gbm_task1(daily: pl.DataFrame) -> pl.DataFrame:
    from sklearn.ensemble import HistGradientBoostingClassifier

    d = daily.sort("subset", "vehicle_id", "day").with_columns(
        [(pl.col(f) - pl.col(f).shift(1).over("subset", "vehicle_id")).alias(f"d_{f}") for f in FEATURES]
    )
    cols = FEATURES + [f"d_{f}" for f in FEATURES]
    preds = []
    for ft in FAULT_TYPES:
        subs = [s for s, t in TYPES_BY_SUBSET.items() if ft in t]
        part = d.filter(pl.col("subset").is_in(subs))
        tr, te = part.filter(pl.col("split") == "train"), part.filter(pl.col("split") == "test")
        model = HistGradientBoostingClassifier(max_iter=200, learning_rate=0.1, random_state=0)
        model.fit(tr.select(cols).to_numpy(), tr[ft].to_numpy())
        p = model.predict_proba(te.select(cols).to_numpy())[:, 1]
        preds.append(
            te.select("subset", "vehicle_id", "day", pl.lit(ft).alias("fault_type")).with_columns(pl.Series("score", p))
        )
    return pl.concat(preds)


def main() -> None:
    if len(sys.argv) not in (2, 3):
        sys.exit(__doc__)
    root = Path(sys.argv[1])
    out = Path(sys.argv[2]) if len(sys.argv) == 3 else root / "benchmark" / "baselines"
    out.mkdir(parents=True, exist_ok=True)
    np.random.seed(0)
    drives, daily = load(root)
    labels = pl.read_csv(root / "benchmark" / "task1_labels.csv", try_parse_dates=True)
    faults = pl.read_csv(root / "benchmark" / "task2_faults.csv")
    splits = pl.read_csv(root / "benchmark" / "splits.csv")
    pl.Config.set_tbl_hide_dataframe_shape(True)
    pl.Config.set_float_precision(3)

    rules = fit_rules(daily)
    r1 = rules_task1(daily, rules)
    r1.write_csv(out / "rules_task1.csv")
    print("Task 1, rules:\n", score_task1(r1, labels))
    g1 = gbm_task1(daily)
    g1.write_csv(out / "gbm_task1.csv")
    print("Task 1, gbm:\n", score_task1(g1, labels))
    r2 = rules_task2(drives, rules)
    r2.write_csv(out / "rules_task2.csv")
    print("Task 2, rules:\n", score_task2(r2, faults, splits))


if __name__ == "__main__":
    main()
