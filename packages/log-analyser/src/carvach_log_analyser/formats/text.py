# Copyright 2026 CarVach
# SPDX-License-Identifier: Apache-2.0
"""Text log reader for head-unit and ECU logs.

Recognises, line by line:

* Android logcat ``threadtime``: ``01-04 08:00:00.123  1234  1250 E Tag: message``
* syslog (RFC 3164 style): ``Jan  4 08:00:00 host app[123]: message``
* ISO-8601 prefixed lines: ``2027-01-04T08:00:00.123Z ERROR [app] message`` and
  common variants with a space separator, comma milliseconds and ``app:`` tags.

Lines that match none of these keep their text; their level is guessed from
keywords and their time is null. Formats without a year use ``year``; times
are taken as UTC shifted by ``tz_offset_hours``.
"""

from __future__ import annotations

import datetime as dt
import re
from collections.abc import Iterator
from dataclasses import dataclass
from typing import TextIO

LEVEL_ALIASES = {
    "v": "verbose",
    "verbose": "verbose",
    "trace": "verbose",
    "d": "debug",
    "debug": "debug",
    "dbg": "debug",
    "i": "info",
    "info": "info",
    "notice": "info",
    "inf": "info",
    "w": "warn",
    "warn": "warn",
    "warning": "warn",
    "wrn": "warn",
    "e": "error",
    "error": "error",
    "err": "error",
    "f": "fatal",
    "fatal": "fatal",
    "crit": "fatal",
    "critical": "fatal",
    "a": "fatal",
    "assert": "fatal",
    "alert": "fatal",
    "emerg": "fatal",
    "panic": "fatal",
}

LOGCAT_RE = re.compile(
    r"^(\d{2})-(\d{2})\s+(\d{2}):(\d{2}):(\d{2})\.(\d{3})\s+(\d+)\s+(\d+)\s+([VDIWEFA])\s+([^:]*?)\s*:\s?(.*)$"
)
SYSLOG_RE = re.compile(
    r"^([A-Z][a-z]{2})\s+(\d{1,2})\s+(\d{2}):(\d{2}):(\d{2})\s+(\S+)\s+([^:\[\s]+)(?:\[(\d+)\])?:\s?(.*)$"
)
ISO_RE = re.compile(
    r"^(\d{4}-\d{2}-\d{2})[T ](\d{2}:\d{2}:\d{2})(?:[.,](\d{1,6}))?(Z|[+-]\d{2}:?\d{2})?\s+"
    r"(?:\[?(VERBOSE|TRACE|DEBUG|INFO|NOTICE|WARN|WARNING|ERROR|ERR|FATAL|CRITICAL|CRIT)\]?\s+)?"
    r"(?:\[([^\]]+)\]\s*|([A-Za-z0-9_.\-/]+):\s+)?(.*)$",
    re.IGNORECASE,
)
_KEYWORD_RE = re.compile(r"\b(FATAL|CRITICAL|PANIC|ERROR|ERR|WARN|WARNING)\b", re.IGNORECASE)
MONTHS = {
    m: i for i, m in enumerate(("Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"), 1)
}


@dataclass
class TextRecord:
    index: int  # line number, 1-based
    time: float | None
    host: str
    app: str
    ctx: str
    level: str
    message: str
    fmt: str


def _epoch(year: int, month: int, day: int, h: int, m: int, s: int, us: int, tz_offset_hours: float) -> float | None:
    try:
        d = dt.datetime(year, month, day, h, m, s, us, tzinfo=dt.UTC)
    except ValueError:
        return None
    return d.timestamp() - tz_offset_hours * 3600.0


def parse_line(line: str, lineno: int, year: int, tz_offset_hours: float = 0.0) -> TextRecord | None:
    line = line.rstrip("\r\n")
    if not line.strip():
        return None
    m = LOGCAT_RE.match(line)
    if m:
        mo, d, h, mi, s, ms, pid, tid, lvl, tag, msg = m.groups()
        t = _epoch(year, int(mo), int(d), int(h), int(mi), int(s), int(ms) * 1000, tz_offset_hours)
        return TextRecord(lineno, t, "", tag.strip(), f"{pid}/{tid}", LEVEL_ALIASES[lvl.lower()], msg, "logcat")
    m = ISO_RE.match(line)
    if m:
        date, clock, frac, tz, lvl, tag1, tag2, msg = m.groups()
        y, mo, d = (int(x) for x in date.split("-"))
        h, mi, s = (int(x) for x in clock.split(":"))
        us = int((frac or "0").ljust(6, "0"))
        offset = tz_offset_hours
        if tz and tz.upper() != "Z":
            sign = 1 if tz[0] == "+" else -1
            digits = tz[1:].replace(":", "")
            offset = sign * (int(digits[:2]) + int(digits[2:]) / 60)
        elif tz:
            offset = 0.0
        t = _epoch(y, mo, d, h, mi, s, us, offset)
        level = LEVEL_ALIASES.get((lvl or "").lower()) or _guess_level(msg)
        return TextRecord(lineno, t, "", (tag1 or tag2 or "").strip(), "", level, msg, "iso")
    m = SYSLOG_RE.match(line)
    if m and m.group(1) in MONTHS:
        mon, d, h, mi, s, host, app, pid, msg = m.groups()
        t = _epoch(year, MONTHS[mon], int(d), int(h), int(mi), int(s), 0, tz_offset_hours)
        return TextRecord(lineno, t, host, app, pid or "", _guess_level(msg), msg, "syslog")
    return TextRecord(lineno, None, "", "", "", _guess_level(line), line, "plain")


def _guess_level(text: str) -> str:
    m = _KEYWORD_RE.search(text)
    if not m:
        return "info"
    return LEVEL_ALIASES[m.group(1).lower()]


def iter_text(fh: TextIO, year: int, tz_offset_hours: float = 0.0) -> Iterator[TextRecord]:
    for lineno, line in enumerate(fh, 1):
        rec = parse_line(line, lineno, year, tz_offset_hours)
        if rec is not None:
            yield rec
