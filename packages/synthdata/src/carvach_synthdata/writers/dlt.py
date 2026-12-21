# Copyright 2026 CarVach
# SPDX-License-Identifier: Apache-2.0
"""Minimal DLT (Diagnostic Log and Trace) file writer.

Written from the public AUTOSAR / COVESA DLT protocol description. Each record
is a storage header (as written by loggers to file), a standard header with ECU
id, session id and timestamp, an extended header, and a verbose payload.
Supported argument types: strings (UTF-8), bool, signed and unsigned 32-bit
integers, and 64-bit floats.
"""

from __future__ import annotations

import struct
from dataclasses import dataclass
from typing import BinaryIO

LEVELS = {"fatal": 1, "error": 2, "warn": 3, "info": 4, "debug": 5, "verbose": 6}

# Header-type flags (HTYP).
UEH, MSBF, WEID, WSID, WTMS = 0x01, 0x02, 0x04, 0x08, 0x10
VERSION_1 = 0x20

# Argument type-info flags.
TYLE_8, TYLE_32, TYLE_64 = 0x1, 0x3, 0x4
T_BOOL, T_SINT, T_UINT, T_FLOA, T_STRG = 0x10, 0x20, 0x40, 0x80, 0x200
SCOD_UTF8 = 0x1 << 15


def _id4(text: str) -> bytes:
    return text.encode("ascii", "replace")[:4].ljust(4, b"\x00")


def encode_arg(value: object) -> bytes:
    """Encode one verbose argument, little-endian (MSBF clear)."""
    if isinstance(value, bool):
        return struct.pack("<IB", T_BOOL | TYLE_8, int(value))
    if isinstance(value, int):
        if value < 0:
            return struct.pack("<Ii", T_SINT | TYLE_32, value)
        return struct.pack("<II", T_UINT | TYLE_32, value)
    if isinstance(value, float):
        return struct.pack("<Id", T_FLOA | TYLE_64, value)
    data = str(value).encode("utf-8") + b"\x00"
    return struct.pack("<IH", T_STRG | SCOD_UTF8, len(data)) + data


@dataclass
class DltRecord:
    time: float  # epoch seconds, written to the storage header
    uptime_s: float  # seconds since ECU start, written as 0.1 ms ticks
    ecu: str
    app: str
    ctx: str
    level: str
    args: tuple[object, ...]
    session: int = 0


def encode_record(rec: DltRecord, counter: int) -> bytes:
    payload = b"".join(encode_arg(a) for a in rec.args)
    htyp = UEH | WEID | WSID | WTMS | VERSION_1
    std_len = 4 + 4 + 4 + 4  # base + ecu + session + timestamp
    length = std_len + 10 + len(payload)
    seconds = int(rec.time)
    micros = round((rec.time - seconds) * 1e6)
    if micros >= 1_000_000:
        seconds, micros = seconds + 1, micros - 1_000_000
    storage = b"DLT\x01" + struct.pack("<Ii", seconds, micros) + _id4(rec.ecu)
    ticks = max(0, int(rec.uptime_s * 10_000)) & 0xFFFFFFFF
    standard = (
        struct.pack(">BBH", htyp, counter & 0xFF, length)
        + _id4(rec.ecu)
        + struct.pack(">II", rec.session & 0xFFFFFFFF, ticks)
    )
    msin = (LEVELS[rec.level] << 4) | (0 << 1) | 1  # log message, verbose
    extended = struct.pack(">BB", msin, len(rec.args)) + _id4(rec.app) + _id4(rec.ctx)
    return storage + standard + extended + payload


def write_dlt(fh: BinaryIO, records: list[DltRecord]) -> int:
    """Write records in order; returns the number written."""
    counters: dict[str, int] = {}
    for rec in records:
        c = counters.get(rec.ecu, 0)
        fh.write(encode_record(rec, c))
        counters[rec.ecu] = c + 1
    return len(records)
