# Copyright 2026 CarVach
# SPDX-License-Identifier: Apache-2.0
"""Failure clustering by log template mining.

A compact implementation of the fixed-depth parse-tree idea published as
"Drain" (He et al., ICWS 2017), written from the paper's description:

1. Mask obvious variables (numbers, hex, ids, paths) with ``<*>``.
2. Route each message by token count and its first ``depth - 2`` tokens
   (the paper counts the root and leaf layers in the depth; tokens with digits
   are routed as ``<*>``). cvlog prefixes each line with its app id, so the
   default depth of 3 routes by app and length.
3. In that leaf, join the most similar template if similarity is at least
   ``sim_threshold``; positions that differ become ``<*>``. Otherwise start a
   new template.

Clusters are then ranked by spread (how many files) and size (how many lines).
"""

from __future__ import annotations

import hashlib
import math
import re
from dataclasses import dataclass, field
from typing import Any

import polars as pl

from carvach_log_analyser.schema import LEVEL_ORDER

WILDCARD = "<*>"
_MASKS = (
    re.compile(r"\b0x[0-9a-fA-F]+\b"),
    re.compile(r"\b[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}\b"),
    re.compile(r"\b\d{1,3}(?:\.\d{1,3}){3}(?::\d+)?\b"),
    re.compile(r"(?<![\w.])[-+]?\d+(?:\.\d+)?(?![\w.])"),
)
_SPLIT = re.compile(r"[\s=,:;()\[\]{}\"']+")


def mask(message: str) -> str:
    for pattern in _MASKS:
        message = pattern.sub(WILDCARD, message)
    return message


def tokenize(message: str) -> list[str]:
    return [t for t in _SPLIT.split(mask(message)) if t]


@dataclass(eq=False)
class _Cluster:
    cid: int
    tokens: list[str]
    members: list[int] = field(default_factory=list)

    @property
    def template(self) -> str:
        return " ".join(self.tokens)


class Drain:
    def __init__(self, depth: int = 3, sim_threshold: float = 0.5, max_children: int = 100) -> None:
        self.route_tokens = max(1, depth - 2)
        self.sim_threshold = sim_threshold
        self.max_children = max_children
        self.leaves: dict[tuple[str, ...], list[_Cluster]] = {}
        self.clusters: list[_Cluster] = []

    def _route(self, tokens: list[str]) -> tuple[str, ...]:
        key: list[str] = [str(len(tokens))]
        for tok in tokens[: self.route_tokens]:
            key.append(WILDCARD if any(c.isdigit() for c in tok) else tok)
        return tuple(key)

    @staticmethod
    def _similarity(a: list[str], b: list[str]) -> float:
        same = sum(1 for x, y in zip(a, b, strict=True) if x == y and x != WILDCARD)
        return same / len(a) if a else 1.0

    def add(self, message: str, member: int) -> int:
        tokens = tokenize(message) or [WILDCARD]
        key = self._route(tokens)
        leaf = self.leaves.setdefault(key, [])
        best, best_sim = None, -1.0
        for c in leaf:
            sim = self._similarity(c.tokens, tokens)
            if sim > best_sim:
                best, best_sim = c, sim
        if best is not None and best_sim >= self.sim_threshold:
            best.tokens = [x if x == y else WILDCARD for x, y in zip(best.tokens, tokens, strict=True)]
            best.members.append(member)
            return best.cid
        if len(leaf) >= self.max_children and best is not None:
            best.tokens = [x if x == y else WILDCARD for x, y in zip(best.tokens, tokens, strict=True)]
            best.members.append(member)
            return best.cid
        c = _Cluster(len(self.clusters), tokens, [member])
        leaf.append(c)
        self.clusters.append(c)
        return len(self.clusters) - 1


def cluster_id(template: str) -> str:
    return "C" + hashlib.sha1(template.encode()).hexdigest()[:8]


def assign_clusters(
    events: pl.DataFrame, min_level: str = "warn", sim_threshold: float = 0.5, depth: int = 3
) -> pl.DataFrame:
    """Return the log events at or above ``min_level`` with ``cluster`` and ``template`` columns."""
    floor = LEVEL_ORDER.get(min_level, 4)
    keep = [lvl for lvl, rank in LEVEL_ORDER.items() if rank >= floor and rank > 0]
    logs = events.filter((pl.col("source_type") != "can") & pl.col("level").is_in(keep))
    drain = Drain(depth=depth, sim_threshold=sim_threshold)
    idx = [
        drain.add(f"{app} {msg}" if app else msg, i)
        for i, (app, msg) in enumerate(zip(logs["app"].to_list(), logs["message"].to_list(), strict=True))
    ]
    templates = [drain.clusters[i].template for i in idx]
    return logs.with_columns(
        pl.Series("template", templates, dtype=pl.String),
        pl.Series("cluster", [cluster_id(t) for t in templates], dtype=pl.String),
    )


def rank_clusters(assigned: pl.DataFrame, sort: str = "spread") -> pl.DataFrame:
    """One row per cluster with size, spread, time range and an example line."""
    schema: dict[str, Any] = {
        "cluster": pl.String,
        "template": pl.String,
        "count": pl.UInt32,
        "files": pl.UInt32,
        "worst_level": pl.String,
        "apps": pl.String,
        "first": pl.Datetime("us", "UTC"),
        "last": pl.Datetime("us", "UTC"),
        "example": pl.String,
        "example_message": pl.String,
        "score": pl.Float64,
    }
    if assigned.height == 0:
        return pl.DataFrame(schema=schema)
    ranked = (
        assigned.with_columns(pl.col("level").replace_strict(LEVEL_ORDER, default=0).alias("_lvl"))
        .group_by(["cluster", "template"])
        .agg(
            pl.len().alias("count"),
            pl.col("source_file").n_unique().alias("files"),
            pl.col("level").sort_by("_lvl").last().alias("worst_level"),
            pl.col("app").unique().sort().str.join(",").alias("apps"),
            pl.col("ts").min().alias("first"),
            pl.col("ts").max().alias("last"),
            (pl.col("source_file").first() + ":" + pl.col("record").first().cast(pl.String)).alias("example"),
            pl.col("message").first().alias("example_message"),
            pl.col("_lvl").max().alias("_worst"),
        )
        .with_columns(
            (
                pl.col("count").cast(pl.Float64)
                * (1.0 + pl.col("files").cast(pl.Float64).log(math.e))
                * (1.0 + 0.25 * pl.col("_worst").cast(pl.Float64))
            ).alias("score")
        )
        .drop("_worst")
    )
    order = {
        "spread": (["files", "count"], [True, True]),
        "size": (["count", "files"], [True, True]),
        "score": (["score"], [True]),
    }.get(sort, (["files", "count"], [True, True]))
    return ranked.sort([*order[0], "cluster"], descending=[*order[1], False]).select(list(schema))
