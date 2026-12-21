# Copyright 2026 CarVach
# SPDX-License-Identifier: Apache-2.0
"""Compare two runs or builds: error clusters, findings and CAN timing."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

import polars as pl

from carvach_log_analyser.cluster import assign_clusters
from carvach_log_analyser.detect import find_issues

MIN_CYCLIC_FRAMES = 20


@dataclass
class DiffResult:
    clusters: pl.DataFrame  # cluster, template, count_a, count_b, rate_a, rate_b, status
    findings: pl.DataFrame  # title, count_a, count_b, status
    timing: pl.DataFrame  # can_id, name, period_a_ms, period_b_ms, change_pct, status

    def to_json(self) -> dict[str, Any]:
        def rows(df: pl.DataFrame) -> list[dict[str, Any]]:
            return list(df.iter_rows(named=True))

        return {"clusters": rows(self.clusters), "findings": rows(self.findings), "timing": rows(self.timing)}


def _hours(events: pl.DataFrame) -> float:
    """Recorded log time in hours, summed per file so gaps between files do not count."""
    spans = (
        events.filter(pl.col("ts").is_not_null())
        .group_by("source_file")
        .agg((pl.col("ts").max() - pl.col("ts").min()).dt.total_seconds().alias("s"))
    )
    total = float(spans["s"].sum()) if spans.height else 0.0
    return max(total / 3600.0, 1e-6)


def _status(a: int, b: int, rate_a: float, rate_b: float, factor: float) -> str:
    if a == 0 and b > 0:
        return "new"
    if b == 0 and a > 0:
        return "missing"
    if rate_b > rate_a * factor:
        return "more"
    if rate_a > rate_b * factor:
        return "fewer"
    return "same"


def diff_runs(
    a: pl.DataFrame,
    b: pl.DataFrame,
    meta_a: dict[str, Any] | None = None,
    meta_b: dict[str, Any] | None = None,
    min_level: str = "warn",
    factor: float = 2.0,
    timing_tolerance: float = 0.1,
) -> DiffResult:
    both = pl.concat(
        [a.with_columns(pl.lit("a").alias("_run")), b.with_columns(pl.lit("b").alias("_run"))],
        how="diagonal_relaxed",
    )
    assigned = assign_clusters(both, min_level=min_level)
    ha, hb = _hours(a), _hours(b)
    counts = (
        assigned.group_by(["cluster", "template"])
        .agg((pl.col("_run") == "a").sum().alias("count_a"), (pl.col("_run") == "b").sum().alias("count_b"))
        .with_columns((pl.col("count_a") / ha).alias("rate_a"), (pl.col("count_b") / hb).alias("rate_b"))
    )
    statuses = [
        _status(r["count_a"], r["count_b"], r["rate_a"], r["rate_b"], factor) for r in counts.iter_rows(named=True)
    ]
    order = {"new": 0, "more": 1, "missing": 2, "fewer": 3, "same": 4}
    clusters = (
        counts.with_columns(pl.Series("status", statuses, dtype=pl.String))
        .with_columns(pl.col("status").replace_strict(order, default=9).alias("_o"))
        .sort(["_o", "count_b", "count_a"], descending=[False, True, True])
        .drop("_o")
    )

    fa = find_issues(a, meta_a).group_by("title").len().rename({"len": "count_a"})
    fb = find_issues(b, meta_b).group_by("title").len().rename({"len": "count_b"})
    findings = fa.join(fb, on="title", how="full", coalesce=True).with_columns(
        pl.col("count_a").fill_null(0), pl.col("count_b").fill_null(0)
    )
    fstat = [
        _status(r["count_a"], r["count_b"], r["count_a"] / ha, r["count_b"] / hb, factor)
        for r in findings.iter_rows(named=True)
    ]
    findings = findings.with_columns(pl.Series("status", fstat, dtype=pl.String)).sort(["status", "title"])

    def periods(ev: pl.DataFrame) -> pl.DataFrame:
        can = ev.filter((pl.col("source_type") == "can") & pl.col("ts").is_not_null())
        if can.height == 0:
            return pl.DataFrame(schema={"can_id": pl.Int64, "name": pl.String, "period_ms": pl.Float64})
        return (
            can.sort(["source_file", "can_id", "ts"])
            .with_columns(
                (pl.col("ts").diff().over(["source_file", "can_id"]).dt.total_microseconds() / 1000.0).alias("dt")
            )
            .filter(pl.col("dt") < 30_000)
            .group_by("can_id")
            .agg(pl.col("app").first().alias("name"), pl.col("dt").median().alias("period_ms"), pl.len().alias("n"))
            # Event-triggered messages (a handful of frames) have no meaningful period.
            .filter(pl.col("n") >= MIN_CYCLIC_FRAMES)
            .drop("n")
        )

    pa, pb = periods(a), periods(b)
    timing = pa.join(pb, on="can_id", how="full", coalesce=True, suffix="_b")
    timing = timing.select(
        "can_id",
        pl.coalesce("name", "name_b").alias("name"),
        pl.col("period_ms").alias("period_a_ms"),
        pl.col("period_ms_b").alias("period_b_ms"),
    ).with_columns(((pl.col("period_b_ms") - pl.col("period_a_ms")) / pl.col("period_a_ms") * 100).alias("change_pct"))
    timing = timing.with_columns(
        pl.when(pl.col("period_a_ms").is_null())
        .then(pl.lit("new"))
        .when(pl.col("period_b_ms").is_null())
        .then(pl.lit("missing"))
        .when(pl.col("change_pct").abs() > timing_tolerance * 100)
        .then(pl.lit("changed"))
        .otherwise(pl.lit("same"))
        .alias("status")
    ).sort("can_id")
    return DiffResult(clusters, findings, timing)
