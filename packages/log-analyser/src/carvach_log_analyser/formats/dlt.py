# Copyright 2026 CarVach
# SPDX-License-Identifier: Apache-2.0
"""DLT (Diagnostic Log and Trace) file reader.

Clean-room implementation from the public AUTOSAR / COVESA DLT protocol
description. Reads files made of storage-header records (what loggers and DLT
Viewer save). Verbose payloads are decoded to text; non-verbose payloads are
shown as message id plus hex, since decoding them needs a FIBEX description.
Corrupt records are skipped by searching for the next storage header.
Files ending in ``.gz`` are unzipped first.
"""

from __future__ import annotations

import gzip
import struct
from collections.abc import Iterator
from dataclasses import dataclass
from pathlib import Path

STORAGE_MAGIC = b"DLT\x01"
UEH, MSBF, WEID, WSID, WTMS = 0x01, 0x02, 0x04, 0x08, 0x10
LOG_LEVELS = {1: "fatal", 2: "error", 3: "warn", 4: "info", 5: "debug", 6: "verbose"}
MESSAGE_TYPES = {0: "log", 1: "app_trace", 2: "nw_trace", 3: "control"}

T_BOOL, T_SINT, T_UINT, T_FLOA, T_ARAY, T_STRG, T_RAWD, T_VARI, T_FIXP, T_TRAI, T_STRU = (
    0x10,
    0x20,
    0x40,
    0x80,
    0x100,
    0x200,
    0x400,
    0x800,
    0x1000,
    0x2000,
    0x4000,
)


@dataclass
class DltMessage:
    index: int
    time: float  # storage header time, epoch seconds
    ecu: str
    app: str
    ctx: str
    level: str
    message: str
    uptime_s: float | None
    session: int | None
    msg_type: str


def _id(raw: bytes) -> str:
    return raw.split(b"\x00", 1)[0].decode("ascii", "replace")


class _Payload:
    def __init__(self, data: bytes, big_endian: bool) -> None:
        self.data, self.pos, self.e = data, 0, ">" if big_endian else "<"

    def take(self, n: int) -> bytes:
        if self.pos + n > len(self.data):
            raise ValueError("truncated payload")
        out = self.data[self.pos : self.pos + n]
        self.pos += n
        return out

    def unpack(self, fmt: str) -> tuple:
        return struct.unpack(self.e + fmt, self.take(struct.calcsize(fmt)))


_INT_FMT = {1: "b", 2: "h", 3: "i", 4: "q"}


def _decode_arg(p: _Payload) -> str:
    (info,) = p.unpack("I")
    tyle = info & 0x0F
    if info & (T_ARAY | T_STRU | T_TRAI | T_FIXP):
        raise ValueError("unsupported argument type")
    if info & T_STRG:
        (length,) = p.unpack("H")
        if info & T_VARI:
            (name_len,) = p.unpack("H")
            p.take(name_len)
        enc = "utf-8" if (info >> 15) & 0x7 == 1 else "latin-1"
        return p.take(length).rstrip(b"\x00").decode(enc, "replace")
    if info & T_RAWD:
        (length,) = p.unpack("H")
        if info & T_VARI:
            (name_len,) = p.unpack("H")
            p.take(name_len)
        return p.take(length).hex()
    if info & T_VARI:
        name_len, unit_len = p.unpack("HH") if not info & T_BOOL else (p.unpack("H")[0], 0)
        p.take(name_len + unit_len)
    if info & T_BOOL:
        return "true" if p.take(1)[0] else "false"
    if info & (T_SINT | T_UINT):
        if tyle == 5:
            raw = p.take(16)
            return str(int.from_bytes(raw, "big" if p.e == ">" else "little", signed=bool(info & T_SINT)))
        fmt = _INT_FMT.get(tyle)
        if fmt is None:
            raise ValueError("bad integer length")
        if info & T_UINT:
            fmt = fmt.upper()
        return str(p.unpack(fmt)[0])
    if info & T_FLOA:
        if tyle == 3:
            return f"{p.unpack('f')[0]:g}"
        if tyle == 4:
            return f"{p.unpack('d')[0]:g}"
        raise ValueError("unsupported float length")
    raise ValueError("unknown argument type")


def decode_verbose(payload: bytes, n_args: int, big_endian: bool) -> str:
    p = _Payload(payload, big_endian)
    parts: list[str] = []
    for _ in range(n_args):
        try:
            parts.append(_decode_arg(p))
        except (ValueError, struct.error):
            parts.append("<undecoded>")
            break
    return " ".join(parts)


def iter_dlt(path: str | Path) -> Iterator[DltMessage]:
    path = Path(path)
    data = path.read_bytes()
    if path.suffix.lower() == ".gz":
        data = gzip.decompress(data)
    pos, index, size = 0, 0, len(data)
    while pos + 20 <= size:
        if data[pos : pos + 4] != STORAGE_MAGIC:
            nxt = data.find(STORAGE_MAGIC, pos + 1)
            if nxt < 0:
                return
            pos = nxt
            continue
        seconds, micros = struct.unpack("<Ii", data[pos + 4 : pos + 12])
        storage_ecu = _id(data[pos + 12 : pos + 16])
        htyp, _mcnt, length = struct.unpack(">BBH", data[pos + 16 : pos + 20])
        start = pos + 16
        end = start + length
        # A record too short for the header fields its flags announce is corrupt.
        hdr = 4 + 4 * (bool(htyp & WEID) + bool(htyp & WSID) + bool(htyp & WTMS))
        if length < hdr or end > size:
            pos += 4
            continue
        q = start + 4
        ecu = storage_ecu
        session = uptime = None
        if htyp & WEID:
            ecu = _id(data[q : q + 4]) or storage_ecu
            q += 4
        if htyp & WSID:
            (session,) = struct.unpack(">I", data[q : q + 4])
            q += 4
        if htyp & WTMS:
            (ticks,) = struct.unpack(">I", data[q : q + 4])
            uptime = ticks / 10_000.0
            q += 4
        app = ctx = ""
        level, msg_type, verbose, n_args = "info", "log", False, 0
        if htyp & UEH and q + 10 <= end:
            msin, n_args = data[q], data[q + 1]
            app, ctx = _id(data[q + 2 : q + 6]), _id(data[q + 6 : q + 10])
            verbose = bool(msin & 0x1)
            mstp = (msin >> 1) & 0x7
            mtin = (msin >> 4) & 0xF
            msg_type = MESSAGE_TYPES.get(mstp, "unknown")
            level = LOG_LEVELS.get(mtin, "info") if mstp == 0 else msg_type
            q += 10
        payload = data[q:end]
        big = bool(htyp & MSBF)
        if verbose:
            text = decode_verbose(payload, n_args, big)
        elif len(payload) >= 4:
            (msg_id,) = struct.unpack(">I" if big else "<I", payload[:4])
            text = f"[non-verbose id={msg_id}] {payload[4:].hex()}"
        else:
            text = payload.hex()
        yield DltMessage(index, seconds + micros / 1e6, ecu, app, ctx, level, text, uptime, session, msg_type)
        index += 1
        pos = end
