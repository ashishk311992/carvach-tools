# Copyright 2026 CarVach
# SPDX-License-Identifier: Apache-2.0
"""Summary statistics of an event table."""

from __future__ import annotations

from typing import Any

import polars as pl

from carvach_log_analyser.schema import LOG_LEVELS


def _iso(value: Any) -> str | None:
    return value.isoformat() if value is not None else None


def summarise(events: pl.DataFrame, window: str = "1h") -> dict[str, Any]:
    """Counts by file, source type, level, ECU/app and time window; first/last error per file."""
    ts = events["ts"].drop_nulls()
    errors = events.filter(pl.col("level").is_in(["error", "fatal"]))

    by_file = (
        events.group_by("source_file")
        .agg(
            pl.col("source_type").first().alias("type"),
            pl.len().alias("events"),
            (pl.col("level").is_in(["error", "fatal"])).sum().alias("errors"),
            (pl.col("level") == "warn").sum().alias("warnings"),
            pl.col("ts").min().alias("start"),
            pl.col("ts").max().alias("end"),
        )
        .sort("source_file")
    )
    first_last = (
        errors.sort(["source_file", "ts", "record"])
        .group_by("source_file", maintain_order=True)
        .agg(
            pl.col("ts").first().alias("first_error_ts"),
            pl.col("message").first().alias("first_error"),
            pl.col("record").first().alias("first_error_record"),
            pl.col("ts").last().alias("last_error_ts"),
            pl.col("message").last().alias("last_error"),
            pl.col("record").last().alias("last_error_record"),
        )
    )
    by_file = by_file.join(first_last, on="source_file", how="left")

    by_level = {
        lvl: int(events.filter(pl.col("level") == lvl).height)
        for lvl in (*LOG_LEVELS, "data", "control", "trace", "app_trace", "nw_trace")
    }
    by_level = {k: v for k, v in by_level.items() if v}
    by_type = dict(events.group_by("source_type").len().sort("source_type").iter_rows())
    logs = events.filter(pl.col("source_type") != "can")
    by_app = (
        logs.group_by(["ecu", "app"])
        .agg(
            pl.len().alias("events"),
            (pl.col("level").is_in(["error", "fatal"])).sum().alias("errors"),
            (pl.col("level") == "warn").sum().alias("warnings"),
        )
        .sort(["errors", "warnings", "events"], descending=True)
    )
    can_msgs = events.filter(pl.col("source_type") == "can").group_by(["can_id", "app"]).len().sort("can_id")
    windows = (
        (
            events.filter(pl.col("ts").is_not_null() & (pl.col("source_type") != "can"))
            .sort("ts")
            .group_by_dynamic("ts", every=window)
            .agg(
                pl.len().alias("events"),
                (pl.col("level").is_in(["error", "fatal"])).sum().alias("errors"),
                (pl.col("level") == "warn").sum().alias("warnings"),
            )
        )
        if logs.height
        else pl.DataFrame()
    )

    return {
        "events": events.height,
        "files": by_file.height,
        "start": _iso(ts.min()) if ts.len() else None,
        "end": _iso(ts.max()) if ts.len() else None,
        "by_type": by_type,
        "by_level": by_level,
        "by_file": by_file,
        "by_app": by_app,
        "can_messages": can_msgs,
        "windows": windows,
    }


def summary_to_json(summary: dict[str, Any]) -> dict[str, Any]:
    out: dict[str, Any] = {}
    for k, v in summary.items():
        if isinstance(v, pl.DataFrame):
            out[k] = [
                {kk: (_iso(vv) if hasattr(vv, "isoformat") else vv) for kk, vv in row.items()}
                for row in v.iter_rows(named=True)
            ]
        else:
            out[k] = v
    return out
