# Copyright 2026 CarVach
# SPDX-License-Identifier: Apache-2.0
"""Score the analyser against the generator's ground truth.

Every labelled fault episode in the logged vehicles should produce a matching
finding (recall), and CAN-gap and signal-range findings on healthy data should
be rare (precision).
"""

from __future__ import annotations

import datetime as dt
from pathlib import Path

import polars as pl

from carvach_log_analyser.detect import find_issues, load_rules
from carvach_log_analyser.schema import read_events


def _episodes(run: Path) -> pl.DataFrame:
    return pl.read_csv(run / "fault_events.csv").with_columns(
        pl.col("start_time").str.to_datetime(time_zone="UTC"),
        pl.col("end_time").str.to_datetime(time_zone="UTC"),
    )


def _matched(
    findings: pl.DataFrame, start: dt.datetime, end: dt.datetime, categories: set[str], slack_s: float = 1.5
) -> bool:
    lo, hi = start - dt.timedelta(seconds=slack_s), end + dt.timedelta(seconds=slack_s)
    hit = findings.filter(pl.col("category").is_in(list(categories)) & (pl.col("end_ts") >= lo) & (pl.col("ts") <= hi))
    return hit.height > 0


EXPECTED = {
    "can_gap": {"can_gap", "can_bus_gap"},
    "dropout": {"signal_range"},
    "crash": {"crash"},
    "warning": {"power", "telltale"},
    "dtc": {"dtc"},
}


def test_recall_against_labels(faulty_run: Path, faulty_events: Path) -> None:
    df, meta = read_events(faulty_events)
    findings = find_issues(df, meta, load_rules("builtin") + load_rules("demo-dbc"))
    episodes = _episodes(faulty_run)
    assert episodes.height > 10
    misses = []
    per_kind: dict[str, list[bool]] = {}
    for ep in episodes.iter_rows(named=True):
        ok = _matched(findings, ep["start_time"], ep["end_time"], EXPECTED[ep["kind"]])
        per_kind.setdefault(ep["kind"], []).append(ok)
        if not ok:
            misses.append(ep)
    for kind, oks in per_kind.items():
        assert sum(oks) / len(oks) >= 0.95, (kind, misses)


def test_precision_on_healthy_fleet(healthy_events: Path) -> None:
    df, meta = read_events(healthy_events)
    findings = find_issues(df, meta, load_rules("builtin") + load_rules("demo-dbc"))
    noisy = findings.filter(
        pl.col("category").is_in(["can_gap", "can_bus_gap", "signal_range", "crash", "dtc", "power", "battery"])
    )
    assert noisy.height == 0, noisy


def test_can_gap_findings_all_explained(faulty_run: Path, faulty_events: Path) -> None:
    df, meta = read_events(faulty_events)
    gaps = find_issues(df, meta).filter(pl.col("category").is_in(["can_gap", "can_bus_gap"]))
    eps = _episodes(faulty_run).filter(pl.col("kind") == "can_gap")
    for g in gaps.iter_rows(named=True):
        assert _matched(
            eps.rename({"start_time": "ts", "end_time": "end_ts"}).with_columns(pl.lit("can_gap").alias("category")),
            g["ts"],
            g["end_ts"],
            {"can_gap"},
        ), g
