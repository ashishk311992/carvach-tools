# Copyright 2026 CarVach
# SPDX-License-Identifier: Apache-2.0
"""The normalised event table every command works on.

One row per log line, DLT message or CAN frame:

=============  ==========================  =============================================
column         type                        meaning
=============  ==========================  =============================================
ts             datetime[us, UTC]           event time (null when the source has none)
source_file    str                         path relative to the ingest root
record         int64                       line number (text, CAN text) or index (DLT, binary)
source_type    str                         ``dlt``, ``can`` or ``text``
ecu            str                         DLT ECU id, CAN channel or syslog host
app            str                         DLT app id, log tag, or CAN message name
context        str                         DLT context id, pid/tid, or CAN id in hex
level          str                         fatal, error, warn, info, debug, verbose, data, control, trace
message        str                         log text, or CAN payload as hex
can_id         int64 (nullable)            CAN arbitration id
signals        struct of float64           decoded DBC signals (CAN rows only)
=============  ==========================  =============================================
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import polars as pl
import pyarrow.parquet as pq

LEVEL_ORDER = {
    "fatal": 6,
    "error": 5,
    "warn": 4,
    "info": 3,
    "debug": 2,
    "verbose": 1,
    "data": 0,
    "control": 0,
    "trace": 0,
    "app_trace": 0,
    "nw_trace": 0,
}
LOG_LEVELS = ("fatal", "error", "warn", "info", "debug", "verbose")

BASE_SCHEMA: dict[str, pl.DataType] = {
    "ts": pl.Datetime("us", "UTC"),
    "source_file": pl.String(),
    "record": pl.Int64(),
    "source_type": pl.String(),
    "ecu": pl.String(),
    "app": pl.String(),
    "context": pl.String(),
    "level": pl.String(),
    "message": pl.String(),
    "can_id": pl.Int64(),
}

META_KEY = b"carvach.ingest"


def empty_events() -> pl.DataFrame:
    return pl.DataFrame(schema=BASE_SCHEMA)


def write_events(df: pl.DataFrame, path: Path, meta: dict[str, Any]) -> None:
    # Polars writes on all cores: about 3x faster than pyarrow here, and a smaller file.
    df.write_parquet(path, compression="zstd", metadata={META_KEY.decode(): json.dumps(meta)})


def read_events(path: str | Path) -> tuple[pl.DataFrame, dict[str, Any]]:
    path = Path(path)
    df = pl.read_parquet(path)
    # Current files keep the ingest metadata in the Parquet footer; files from 0.1.0 kept
    # it in the Arrow schema. Read either.
    md = {**(pq.read_schema(str(path)).metadata or {}), **(pq.read_metadata(str(path)).metadata or {})}
    meta = json.loads(md[META_KEY]) if META_KEY in md else {}
    missing = set(BASE_SCHEMA) - set(df.columns)
    if missing:
        raise ValueError(f"{path} is not a cvlog event table (missing columns {sorted(missing)})")
    return df, meta


def level_rank(level: str) -> int:
    return LEVEL_ORDER.get(level, 0)
