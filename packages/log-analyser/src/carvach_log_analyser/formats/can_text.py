# Copyright 2026 CarVach
# SPDX-License-Identifier: Apache-2.0
"""Readers for text CAN logs: candump ``-l`` format and Vector ASC."""

from __future__ import annotations

import datetime as dt
import re
from collections.abc import Iterator
from dataclasses import dataclass
from typing import TextIO


@dataclass
class CanFrame:
    index: int  # line number (1-based) in the source file
    time: float  # epoch seconds
    channel: str
    can_id: int
    extended: bool
    data: bytes


CANDUMP_RE = re.compile(r"^\((\d+\.\d+)\)\s+(\S+)\s+([0-9A-Fa-f]{1,8})#(#[0-9A-Fa-f])?(R\d?|[0-9A-Fa-f]*)\s*$")


def looks_like_candump(line: str) -> bool:
    return bool(CANDUMP_RE.match(line.strip()))


def iter_candump(fh: TextIO) -> Iterator[CanFrame]:
    for lineno, line in enumerate(fh, 1):
        m = CANDUMP_RE.match(line.strip())
        if not m:
            continue
        ts, chan, cid, _fd_flags, payload = m.groups()
        data = b"" if payload.startswith("R") else bytes.fromhex(payload) if len(payload) % 2 == 0 else b""
        yield CanFrame(lineno, float(ts), chan, int(cid, 16), len(cid) > 3, data)


_ASC_DATE_FORMATS = (
    "%a %b %d %I:%M:%S.%f %p %Y",
    "%a %b %d %I:%M:%S %p %Y",
    "%a %b %d %H:%M:%S.%f %Y",
    "%a %b %d %H:%M:%S %Y",
)
_ASC_FRAME_RE = re.compile(
    r"^\s*(\d+\.\d+)\s+(\d+)\s+([0-9A-Fa-f]+)(x?)\s+(Rx|Tx)\s+d\s+([0-9A-Fa-f]+)\s*((?:[0-9A-Fa-f]{2}\s*)*)",
)


def parse_asc_date(text: str) -> float | None:
    text = " ".join(text.split())
    for fmt in _ASC_DATE_FORMATS:
        try:
            return dt.datetime.strptime(text, fmt).replace(tzinfo=dt.UTC).timestamp()
        except ValueError:
            continue
    return None


def iter_asc(fh: TextIO, tz_offset_hours: float = 0.0) -> Iterator[CanFrame]:
    """Classic CAN frames from an ASC file.

    The header date is taken as UTC shifted by ``tz_offset_hours`` (ASC files
    usually store local time). With absolute timestamps, frame times are offsets
    from that date; relative timestamps are accumulated.
    """
    base = 0.0
    relative = False
    last = 0.0
    for lineno, line in enumerate(fh, 1):
        if line.startswith("date "):
            parsed = parse_asc_date(line[5:].strip())
            if parsed is not None:
                base = parsed - tz_offset_hours * 3600.0
            continue
        if line.startswith("base "):
            relative = "relative" in line
            continue
        m = _ASC_FRAME_RE.match(line)
        if not m:
            continue
        ts, chan, cid, ext, _dir, dlc, data_hex = m.groups()
        t = float(ts)
        if relative:
            last += t
            t = last
        data = bytes.fromhex("".join(data_hex.split()))[: int(dlc, 16)]
        yield CanFrame(lineno, base + t, chan, int(cid, 16), bool(ext), data)
