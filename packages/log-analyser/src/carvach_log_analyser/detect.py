# Copyright 2026 CarVach
# SPDX-License-Identifier: Apache-2.0
"""Findings: flag issues in an event table.

Built-in detectors (always on):

* ``log_error`` / ``log_fatal``: error and fatal log lines not already explained by a rule.
* ``can_gap``: a cyclic CAN message missing for longer than ``gap_factor`` times its
  observed period; gaps that hit most messages at once become one ``can_bus_gap``.
* ``signal_range``: decoded values outside the DBC minimum and maximum, merged into episodes.

Rule-driven detectors come from YAML rule files (see ``data/rules/builtin.yaml``).
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from importlib import resources
from pathlib import Path
from typing import Any

import polars as pl
import yaml

SEVERITY_ORDER = {"critical": 4, "error": 3, "warning": 2, "info": 1}
RULE_TYPES = ("log_pattern", "signal_threshold", "signal_spread", "signal_event")
OPS = {"<", "<=", ">", ">=", "==", "!="}

FINDING_SCHEMA: dict[str, pl.DataType] = {
    "ts": pl.Datetime("us", "UTC"),
    "end_ts": pl.Datetime("us", "UTC"),
    "source_file": pl.String(),
    "record": pl.Int64(),
    "category": pl.String(),
    "rule_id": pl.String(),
    "severity": pl.String(),
    "title": pl.String(),
    "detail": pl.String(),
    "ecu": pl.String(),
    "app": pl.String(),
    "count": pl.Int64(),
}


class RuleError(ValueError):
    pass


@dataclass
class Rule:
    id: str
    type: str
    category: str
    severity: str
    title: str
    pattern: str | None = None
    signal: str | None = None
    minus: str | None = None
    op: str | None = None
    value: float | None = None
    merge_gap_s: float = 1.0
    format: str | None = None
    extra: dict[str, Any] = field(default_factory=dict)

    @classmethod
    def from_dict(cls, raw: dict[str, Any], origin: str) -> Rule:
        for key in ("id", "type", "title"):
            if key not in raw:
                raise RuleError(f"{origin}: rule needs '{key}'")
        r = cls(
            id=str(raw["id"]),
            type=str(raw["type"]),
            category=str(raw.get("category", raw["id"])),
            severity=str(raw.get("severity", "warning")),
            title=str(raw["title"]),
            pattern=raw.get("pattern"),
            signal=raw.get("signal"),
            minus=raw.get("minus"),
            op=raw.get("op"),
            value=None if raw.get("value") is None else float(raw["value"]),
            merge_gap_s=float(raw.get("merge_gap_s", 1.0)),
            format=raw.get("format"),
        )
        if r.type not in RULE_TYPES:
            raise RuleError(f"{origin}: rule {r.id}: unknown type {r.type!r}; use one of {RULE_TYPES}")
        if r.severity not in SEVERITY_ORDER:
            raise RuleError(f"{origin}: rule {r.id}: severity must be one of {list(SEVERITY_ORDER)}")
        if r.type == "log_pattern":
            if not r.pattern:
                raise RuleError(f"{origin}: rule {r.id}: log_pattern needs 'pattern'")
            try:
                re.compile(r.pattern)
            except re.error as exc:
                raise RuleError(f"{origin}: rule {r.id}: bad pattern: {exc}") from exc
        else:
            if not r.signal:
                raise RuleError(f"{origin}: rule {r.id}: needs 'signal'")
            if r.type in ("signal_threshold", "signal_spread") and (r.op not in OPS or r.value is None):
                raise RuleError(f"{origin}: rule {r.id}: needs 'op' (one of {sorted(OPS)}) and 'value'")
            if r.type == "signal_spread" and not r.minus:
                raise RuleError(f"{origin}: rule {r.id}: signal_spread needs 'minus'")
        return r


def packaged_rule_sets() -> list[str]:
    folder = resources.files("carvach_log_analyser") / "data" / "rules"
    return sorted(p.name.removesuffix(".yaml") for p in folder.iterdir() if p.name.endswith(".yaml"))


def load_rules(source: str | Path) -> list[Rule]:
    """Load a rule file, or a packaged rule set by name (e.g. ``builtin``, ``demo-dbc``)."""
    src = str(source)
    if src in packaged_rule_sets() and not Path(src).exists():
        text = (resources.files("carvach_log_analyser") / "data" / "rules" / f"{src}.yaml").read_text("utf-8")
    else:
        text = Path(src).read_text(encoding="utf-8")
    raw = yaml.safe_load(text) or {}
    items = raw.get("rules", []) if isinstance(raw, dict) else None
    if not isinstance(items, list):
        raise RuleError(f"{src}: expected a top-level 'rules' list")
    return [Rule.from_dict(item, src) for item in items]


def _empty() -> pl.DataFrame:
    return pl.DataFrame(schema=FINDING_SCHEMA)


def _compare(col: pl.Expr, op: str, value: float) -> pl.Expr:
    return {
        "<": col < value,
        "<=": col <= value,
        ">": col > value,
        ">=": col >= value,
        "==": col == value,
        "!=": col != value,
    }[op]


def _episodes(hits: pl.DataFrame, merge_gap_s: float) -> pl.DataFrame:
    """Merge hits (ts, source_file, record, app, ecu, value) into episodes per file."""
    if hits.height == 0:
        return hits
    gap = pl.duration(microseconds=int(merge_gap_s * 1e6))
    return (
        hits.sort(["source_file", "ts"])
        .with_columns(
            ((pl.col("ts").diff().over("source_file") > gap).fill_null(True)).cum_sum().over("source_file").alias("ep")
        )
        .group_by(["source_file", "ep"], maintain_order=True)
        .agg(
            pl.col("ts").first().alias("ts"),
            pl.col("ts").last().alias("end_ts"),
            pl.col("record").first(),
            pl.col("app").first(),
            pl.col("ecu").first(),
            pl.col("value").min().alias("vmin"),
            pl.col("value").max().alias("vmax"),
            pl.len().alias("count"),
        )
    )


def _fmt(v: float) -> str:
    return f"{v:.4g}"


def _dtc_text(value: float) -> str:
    v16 = (int(value) >> 8) & 0xFFFF
    return f"{'PCBU'[(v16 >> 14) & 3]}{(v16 >> 12) & 3}{v16 & 0xFFF:03X}"


def _rows_to_frame(rows: list[dict[str, Any]]) -> pl.DataFrame:
    return pl.DataFrame(rows, schema=FINDING_SCHEMA) if rows else _empty()


def _signals_frame(events: pl.DataFrame, names: list[str]) -> pl.DataFrame | None:
    if "signals" not in events.columns:
        return None
    fields = {f.name for f in events.schema["signals"].fields}  # type: ignore[attr-defined]
    wanted = [n for n in names if n in fields]
    if not wanted:
        return None
    return events.filter(pl.col("source_type") == "can").select(
        "ts", "source_file", "record", "app", "ecu", *[pl.col("signals").struct.field(n).alias(n) for n in wanted]
    )


def detect_log_patterns(events: pl.DataFrame, rules: list[Rule]) -> tuple[pl.DataFrame, set[tuple[str, int]]]:
    logs = events.filter(pl.col("source_type") != "can")
    rows: list[dict[str, Any]] = []
    matched: set[tuple[str, int]] = set()
    for rule in (r for r in rules if r.type == "log_pattern"):
        assert rule.pattern is not None
        regex = re.compile(rule.pattern)
        hits = logs.filter(pl.col("message").str.contains(rule.pattern))
        for row in hits.iter_rows(named=True):
            m = regex.search(row["message"] or "")
            groups = {k: v for k, v in (m.groupdict() if m else {}).items() if v is not None}
            try:
                title = rule.title.format(**groups)
            except (KeyError, IndexError):
                title = rule.title
            matched.add((row["source_file"], row["record"]))
            rows.append(
                {
                    "ts": row["ts"],
                    "end_ts": row["ts"],
                    "source_file": row["source_file"],
                    "record": row["record"],
                    "category": rule.category,
                    "rule_id": rule.id,
                    "severity": rule.severity,
                    "title": title,
                    "detail": row["message"],
                    "ecu": row["ecu"],
                    "app": row["app"],
                    "count": 1,
                }
            )
    return _rows_to_frame(rows), matched


def detect_log_levels(events: pl.DataFrame, already: set[tuple[str, int]]) -> pl.DataFrame:
    errs = events.filter((pl.col("source_type") != "can") & pl.col("level").is_in(["error", "fatal"]))
    rows = []
    for row in errs.iter_rows(named=True):
        if (row["source_file"], row["record"]) in already:
            continue
        fatal = row["level"] == "fatal"
        who = row["app"] or row["ecu"] or "log"
        rows.append(
            {
                "ts": row["ts"],
                "end_ts": row["ts"],
                "source_file": row["source_file"],
                "record": row["record"],
                "category": "log_fatal" if fatal else "log_error",
                "rule_id": "log-level",
                "severity": "critical" if fatal else "error",
                "title": f"{'Fatal' if fatal else 'Error'} log from {who}",
                "detail": row["message"],
                "ecu": row["ecu"],
                "app": row["app"],
                "count": 1,
            }
        )
    return _rows_to_frame(rows)


def detect_can_gaps(events: pl.DataFrame, gap_factor: float = 3.0, session_break_s: float = 30.0) -> pl.DataFrame:
    can = events.filter((pl.col("source_type") == "can") & pl.col("ts").is_not_null())
    if can.height == 0:
        return _empty()
    can = (
        can.select("ts", "source_file", "record", "can_id", "app", "ecu")
        .sort(["source_file", "can_id", "ts"])
        .with_columns((pl.col("ts").diff().over(["source_file", "can_id"]).dt.total_microseconds() / 1e6).alias("dt"))
    )
    periods = (
        can.filter(pl.col("dt") < session_break_s)
        .group_by(["source_file", "can_id"])
        .agg(pl.col("dt").median().alias("period"), pl.len().alias("n"))
        .filter((pl.col("n") >= 20) & (pl.col("period") < 5.0))
    )
    gaps = (
        can.join(periods, on=["source_file", "can_id"])
        .filter(
            (pl.col("dt") > pl.col("period") * gap_factor)
            & (pl.col("dt") > pl.col("period") + 0.05)
            & (pl.col("dt") < session_break_s)
        )
        .with_columns((pl.col("ts") - pl.duration(microseconds=(pl.col("dt") * 1e6).cast(pl.Int64))).alias("gap_start"))
    )
    rows: list[dict[str, Any]] = []
    for (src,), file_gaps in gaps.group_by(["source_file"], maintain_order=True):
        n_cyclic = periods.filter(pl.col("source_file") == src).height
        items = sorted(file_gaps.iter_rows(named=True), key=lambda r: r["gap_start"])
        groups: list[list[dict[str, Any]]] = []
        for it in items:
            if groups and it["gap_start"] <= max(g["ts"] for g in groups[-1]):
                groups[-1].append(it)
            else:
                groups.append([it])
        for g in groups:
            ids = {it["can_id"] for it in g}
            start = min(it["gap_start"] for it in g)
            end = max(it["ts"] for it in g)
            ms = (end - start).total_seconds() * 1000
            first = min(g, key=lambda it: it["gap_start"])
            if len(ids) >= max(2, int(0.8 * n_cyclic)):
                rows.append(
                    {
                        "ts": start,
                        "end_ts": end,
                        "source_file": src,
                        "record": first["record"],
                        "category": "can_bus_gap",
                        "rule_id": "can-gap",
                        "severity": "error",
                        "title": "CAN bus silent",
                        "detail": f"{len(ids)} of {n_cyclic} cyclic messages missing for {ms:.0f} ms",
                        "ecu": first["ecu"],
                        "app": "",
                        "count": len(ids),
                    }
                )
                continue
            for it in g:
                gap_ms = it["dt"] * 1000
                rows.append(
                    {
                        "ts": it["gap_start"],
                        "end_ts": it["ts"],
                        "source_file": src,
                        "record": it["record"],
                        "category": "can_gap",
                        "rule_id": "can-gap",
                        "severity": "warning",
                        "title": f"CAN message missing: {it['app']} (0x{it['can_id']:X})",
                        "detail": f"no frame for {gap_ms:.0f} ms (period {it['period'] * 1000:.0f} ms)",
                        "ecu": it["ecu"],
                        "app": it["app"],
                        "count": 1,
                    }
                )
    return _rows_to_frame(rows)


def detect_signal_range(events: pl.DataFrame, meta: dict[str, Any], merge_gap_s: float = 1.0) -> pl.DataFrame:
    info = {
        k: v
        for k, v in (meta.get("signals") or {}).items()
        if v.get("minimum") is not None and v.get("maximum") is not None and v["maximum"] > v["minimum"]
    }
    sig = _signals_frame(events, sorted(info))
    if sig is None:
        return _empty()
    rows: list[dict[str, Any]] = []
    for name, si in sorted(info.items()):
        if name not in sig.columns:
            continue
        lo, hi = float(si["minimum"]), float(si["maximum"])
        hits = sig.filter((pl.col(name) < lo) | (pl.col(name) > hi)).select(
            "ts", "source_file", "record", "app", "ecu", pl.col(name).alias("value")
        )
        for ep in _episodes(hits, merge_gap_s).iter_rows(named=True):
            rows.append(
                {
                    "ts": ep["ts"],
                    "end_ts": ep["end_ts"],
                    "source_file": ep["source_file"],
                    "record": ep["record"],
                    "category": "signal_range",
                    "rule_id": "dbc-range",
                    "severity": "warning",
                    "title": f"{name} outside DBC range",
                    "detail": f"{ep['count']} frames, values {_fmt(ep['vmin'])}..{_fmt(ep['vmax'])} "
                    f"(range {_fmt(lo)}..{_fmt(hi)} {si.get('unit', '')})".rstrip(),
                    "ecu": ep["ecu"],
                    "app": ep["app"],
                    "count": ep["count"],
                }
            )
    return _rows_to_frame(rows)


def detect_signal_rules(events: pl.DataFrame, rules: list[Rule]) -> pl.DataFrame:
    sig_rules = [r for r in rules if r.type != "log_pattern"]
    names = sorted({n for r in sig_rules for n in (r.signal, r.minus) if n})
    sig = _signals_frame(events, names)
    if sig is None:
        return _empty()
    rows: list[dict[str, Any]] = []
    for rule in sig_rules:
        assert rule.signal is not None
        if rule.signal not in sig.columns or (rule.minus and rule.minus not in sig.columns):
            continue
        expr = pl.col(rule.signal) - pl.col(rule.minus) if rule.minus else pl.col(rule.signal)
        base = sig.with_columns(expr.alias("value")).filter(pl.col("value").is_not_null())
        if rule.type == "signal_event":
            for row in base.filter(pl.col("value") != 0).iter_rows(named=True):
                shown = _dtc_text(row["value"]) if rule.format == "dtc" else _fmt(row["value"])
                rows.append(
                    {
                        "ts": row["ts"],
                        "end_ts": row["ts"],
                        "source_file": row["source_file"],
                        "record": row["record"],
                        "category": rule.category,
                        "rule_id": rule.id,
                        "severity": rule.severity,
                        "title": rule.title.format(value=shown),
                        "detail": f"{rule.signal}={shown}",
                        "ecu": row["ecu"],
                        "app": row["app"],
                        "count": 1,
                    }
                )
            continue
        assert rule.op is not None and rule.value is not None
        hits = base.filter(_compare(pl.col("value"), rule.op, rule.value))
        what = f"{rule.signal} - {rule.minus}" if rule.minus else rule.signal
        for ep in _episodes(
            hits.select("ts", "source_file", "record", "app", "ecu", "value"), rule.merge_gap_s
        ).iter_rows(named=True):
            rows.append(
                {
                    "ts": ep["ts"],
                    "end_ts": ep["end_ts"],
                    "source_file": ep["source_file"],
                    "record": ep["record"],
                    "category": rule.category,
                    "rule_id": rule.id,
                    "severity": rule.severity,
                    "title": rule.title,
                    "detail": f"{what} {rule.op} {_fmt(rule.value)}: {ep['count']} frames, "
                    f"values {_fmt(ep['vmin'])}..{_fmt(ep['vmax'])}",
                    "ecu": ep["ecu"],
                    "app": ep["app"],
                    "count": ep["count"],
                }
            )
    return _rows_to_frame(rows)


def find_issues(
    events: pl.DataFrame,
    meta: dict[str, Any] | None = None,
    rules: list[Rule] | None = None,
    gap_factor: float = 3.0,
    session_break_s: float = 30.0,
) -> pl.DataFrame:
    """Run every detector and return findings sorted by time."""
    meta = meta or {}
    rules = rules if rules is not None else load_rules("builtin")
    patterns, matched = detect_log_patterns(events, rules)
    parts = [
        patterns,
        detect_log_levels(events, matched),
        detect_can_gaps(events, gap_factor, session_break_s),
        detect_signal_range(events, meta),
        detect_signal_rules(events, rules),
    ]
    out = pl.concat([p for p in parts if p.height], how="vertical") if any(p.height for p in parts) else _empty()
    return out.sort(["ts", "source_file", "record"], nulls_last=True)


def summarise_findings(findings: pl.DataFrame) -> pl.DataFrame:
    """Group findings by title: how many, how bad, where and when."""
    if findings.height == 0:
        return pl.DataFrame(
            schema={
                "severity": pl.String,
                "category": pl.String,
                "title": pl.String,
                "findings": pl.UInt32,
                "files": pl.UInt32,
                "first": FINDING_SCHEMA["ts"],
                "last": FINDING_SCHEMA["ts"],
                "example": pl.String,
            }
        )
    return (
        findings.group_by(["severity", "category", "title"])
        .agg(
            pl.len().alias("findings"),
            pl.col("source_file").n_unique().alias("files"),
            pl.col("ts").min().alias("first"),
            pl.col("ts").max().alias("last"),
            (pl.col("source_file").first() + ":" + pl.col("record").first().cast(pl.String)).alias("example"),
        )
        .with_columns(pl.col("severity").replace_strict(SEVERITY_ORDER, default=0).alias("_rank"))
        .sort(["_rank", "findings"], descending=True)
        .drop("_rank")
    )
