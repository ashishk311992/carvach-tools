# Copyright 2026 CarVach
# SPDX-License-Identifier: Apache-2.0
"""Ingest: find log files, detect their format and build one event table."""

from __future__ import annotations

import datetime as dt
import gzip
import io
import os
from collections import defaultdict
from collections.abc import Iterable
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any, TextIO

import numpy as np
import polars as pl

from carvach_log_analyser import __version__
from carvach_log_analyser.dbc import DbcSet
from carvach_log_analyser.formats.can_text import CanFrame, iter_asc, iter_candump, looks_like_candump
from carvach_log_analyser.formats.dlt import iter_dlt
from carvach_log_analyser.formats.text import iter_text
from carvach_log_analyser.schema import BASE_SCHEMA, empty_events

SIG_PREFIX = "sig::"
TEXT_SUFFIXES = {".log", ".txt", ".logcat", ".syslog", ".out"}
BINARY_CAN_SUFFIXES = {".blf", ".trc", ".mf4"}
SKIP_SUFFIXES = {".parquet", ".csv", ".dbc", ".json", ".jsonl", ".yaml", ".yml", ".html", ".md", ".zip"}


@dataclass
class FileResult:
    path: str
    kind: str
    rows: int
    error: str = ""


@dataclass
class IngestResult:
    events: pl.DataFrame
    files: list[FileResult] = field(default_factory=list)
    meta: dict[str, Any] = field(default_factory=dict)


def _open_text(path: Path) -> TextIO:
    if path.suffix == ".gz":
        return io.TextIOWrapper(gzip.open(path, "rb"), encoding="utf-8", errors="replace")
    return open(path, encoding="utf-8", errors="replace")


def _base_suffix(path: Path) -> str:
    return Path(path.stem).suffix.lower() if path.suffix.lower() == ".gz" else path.suffix.lower()


def detect_kind(path: Path) -> str | None:
    """Return 'dlt', 'candump', 'asc', 'can-binary', 'text' or None (skip)."""
    suffix = _base_suffix(path)
    if suffix in SKIP_SUFFIXES:
        return None
    if suffix == ".dlt":
        return "dlt"
    if suffix == ".asc":
        return "asc"
    if suffix in BINARY_CAN_SUFFIXES:
        return "can-binary"
    if suffix in TEXT_SUFFIXES or suffix == "":
        try:
            with _open_text(path) as fh:
                for _ in range(20):
                    line = fh.readline()
                    if not line:
                        break
                    if line.strip():
                        return "candump" if looks_like_candump(line) else "text"
        except OSError:
            return None
        return "text"
    if path.suffix.lower() != ".gz":
        try:
            with open(path, "rb") as fh:
                if fh.read(4) == b"DLT\x01":
                    return "dlt"
        except OSError:
            return None
    return None


def discover(paths: Iterable[str | Path]) -> tuple[Path, list[Path]]:
    """Expand files and folders (recursively). Returns (root, files)."""
    files: list[Path] = []
    resolved = [Path(p).resolve() for p in paths]
    for p in resolved:
        if p.is_dir():
            files += sorted(q for q in p.rglob("*") if q.is_file())
        elif p.is_file():
            files.append(p)
        else:
            raise FileNotFoundError(p)
    if len(resolved) == 1 and resolved[0].is_dir():
        root = resolved[0]
    else:
        root = Path(os.path.commonpath([str(p if p.is_dir() else p.parent) for p in resolved]))
    return root, files


def _frame_rows(frames: list[CanFrame], rel: str, dbc: DbcSet) -> pl.DataFrame:
    n = len(frames)
    if n == 0:
        return empty_events()
    times = np.array([f.time for f in frames])
    ids = np.array([f.can_id for f in frames], dtype=np.int64)
    payloads = [f.data for f in frames]
    names = {fid: dbc.message_name(int(fid)) for fid in np.unique(ids)}
    cols: dict[str, Any] = {
        "ts": (np.round(times * 1e6)).astype(np.int64),
        "source_file": [rel] * n,
        "record": np.array([f.index for f in frames], dtype=np.int64),
        "source_type": ["can"] * n,
        "ecu": [f.channel for f in frames],
        "app": [names[f.can_id] or f"0x{f.can_id:X}" for f in frames],
        "context": [f"0x{f.can_id:X}" for f in frames],
        "level": ["data"] * n,
        "message": [p.hex().upper() for p in payloads],
        "can_id": ids,
    }
    if dbc:
        by_id: dict[int, list[int]] = defaultdict(list)
        for i, fid in enumerate(ids):
            by_id[int(fid)].append(i)
        signals: dict[str, np.ndarray] = {}
        for fid, idx in by_id.items():
            decoded = dbc.decode_many(fid, [payloads[i] for i in idx])
            for name, values in decoded.items():
                arr = signals.setdefault(name, np.full(n, np.nan))
                arr[idx] = values
        for name, arr in signals.items():
            cols[SIG_PREFIX + name] = arr
    df = pl.DataFrame(cols)
    sig_cols = [c for c in df.columns if c.startswith(SIG_PREFIX)]
    if sig_cols:
        df = df.with_columns([pl.col(c).fill_nan(None) for c in sig_cols])
    return df


def _ingest_file(path: Path, rel: str, kind: str, dbc: DbcSet, year: int, tz_offset: float) -> pl.DataFrame:
    if kind == "dlt":
        msgs = list(iter_dlt(path))
        if not msgs:
            return empty_events()
        return pl.DataFrame(
            {
                "ts": [round(m.time * 1e6) for m in msgs],
                "source_file": [rel] * len(msgs),
                "record": [m.index for m in msgs],
                "source_type": ["dlt"] * len(msgs),
                "ecu": [m.ecu for m in msgs],
                "app": [m.app for m in msgs],
                "context": [m.ctx for m in msgs],
                "level": [m.level for m in msgs],
                "message": [m.message for m in msgs],
                "can_id": [None] * len(msgs),
            },
            schema_overrides={"ts": pl.Int64, "can_id": pl.Int64},
        )
    if kind in ("candump", "asc"):
        with _open_text(path) as fh:
            frames = list(iter_candump(fh) if kind == "candump" else iter_asc(fh, tz_offset))
        return _frame_rows(frames, rel, dbc)
    if kind == "can-binary":
        from carvach_log_analyser.formats.pycan import iter_pycan

        return _frame_rows(list(iter_pycan(path)), rel, dbc)
    with _open_text(path) as fh:
        recs = list(iter_text(fh, year, tz_offset))
    if not recs:
        return empty_events()
    return pl.DataFrame(
        {
            "ts": [None if r.time is None else round(r.time * 1e6) for r in recs],
            "source_file": [rel] * len(recs),
            "record": [r.index for r in recs],
            "source_type": ["text"] * len(recs),
            "ecu": [r.host for r in recs],
            "app": [r.app for r in recs],
            "context": [r.ctx for r in recs],
            "level": [r.level for r in recs],
            "message": [r.message for r in recs],
            "can_id": [None] * len(recs),
        },
        schema_overrides={"ts": pl.Int64, "can_id": pl.Int64},
    )


def ingest(
    paths: Iterable[str | Path],
    dbc_paths: list[str | Path] | None = None,
    year: int | None = None,
    tz_offset_hours: float = 0.0,
) -> IngestResult:
    """Read every supported file under ``paths`` into one event table."""
    root, files = discover(paths)
    dbc = DbcSet(dbc_paths)
    frames: list[pl.DataFrame] = []
    results: list[FileResult] = []
    for path in files:
        kind = detect_kind(path)
        if kind is None:
            continue
        rel = path.relative_to(root).as_posix() if path.is_relative_to(root) else str(path)
        file_year = year or dt.datetime.fromtimestamp(path.stat().st_mtime, tz=dt.UTC).year
        try:
            df = _ingest_file(path, rel, kind, dbc, file_year, tz_offset_hours)
        except Exception as exc:
            results.append(FileResult(rel, kind, 0, f"{type(exc).__name__}: {exc}"))
            continue
        results.append(FileResult(rel, kind, df.height))
        if df.height:
            frames.append(df.with_columns(pl.col("ts").cast(pl.Int64)))

    if frames:
        events = pl.concat(frames, how="diagonal_relaxed")
    else:
        events = empty_events().with_columns(pl.col("ts").dt.epoch("us"))
    sig_cols = sorted(c for c in events.columns if c.startswith(SIG_PREFIX))
    events = events.with_columns(pl.from_epoch(pl.col("ts"), time_unit="us").dt.replace_time_zone("UTC"))
    if sig_cols:
        events = events.with_columns(
            pl.struct([pl.col(c).alias(c[len(SIG_PREFIX) :]) for c in sig_cols]).alias("signals")
        ).drop(sig_cols)
        # Rows that are not CAN frames carry no signals at all.
        events = events.with_columns(
            pl.when(pl.col("source_type") == "can").then(pl.col("signals")).otherwise(None).alias("signals")
        )
    events = events.select([*BASE_SCHEMA, *(["signals"] if sig_cols else [])])
    events = events.sort(["source_file", "record"])

    meta = {
        "tool": "carvach-log-analyser",
        "version": __version__,
        "root": str(root),
        "dbc": [str(Path(p).resolve()) for p in (dbc_paths or [])],
        "signals": {k: asdict(v) for k, v in dbc.signal_info().items()},
        "cycle_times": {str(k): v for k, v in dbc.cycle_times().items()},
        "files": [asdict(r) for r in results],
        "tz_offset_hours": tz_offset_hours,
    }
    return IngestResult(events, results, meta)
