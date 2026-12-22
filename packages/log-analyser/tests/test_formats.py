# Copyright 2026 CarVach
# SPDX-License-Identifier: Apache-2.0
from __future__ import annotations

import gzip
import io
import struct
from pathlib import Path

from carvach_log_analyser.formats.can_text import iter_asc, iter_candump, looks_like_candump, parse_asc_date
from carvach_log_analyser.formats.dlt import decode_verbose, iter_dlt
from carvach_log_analyser.formats.text import parse_line
from carvach_synthdata.writers.dlt import DltRecord, encode_record


def test_dlt_roundtrip_with_generator_writer(tmp_path: Path) -> None:
    recs = [
        DltRecord(1799049600.5, 1.25, "HU01", "MEDI", "PLAY", "info", ("Track changed id", 42)),
        DltRecord(1799049601.0, 1.75, "GW01", "CANG", "RX", "error", ("value", -7, 2.5, True)),
    ]
    p = tmp_path / "a.dlt"
    p.write_bytes(b"".join(encode_record(r, i) for i, r in enumerate(recs)))
    out = list(iter_dlt(p))
    assert [m.message for m in out] == ["Track changed id 42", "value -7 2.5 true"]
    assert [m.level for m in out] == ["info", "error"]
    assert out[0].ecu == "HU01" and out[1].app == "CANG" and out[1].ctx == "RX"
    assert abs(out[0].time - 1799049600.5) < 1e-6 and out[0].uptime_s == 1.25


def _storage(ecu: bytes = b"ECU1") -> bytes:
    return b"DLT\x01" + struct.pack("<Ii", 1799049600, 0) + ecu


def test_dlt_big_endian_nonverbose_and_resync(tmp_path: Path) -> None:
    # Big-endian verbose message with a named (VARI) uint16 argument.
    arg = struct.pack(">IHHH", 0x40 | 0x2 | 0x800, 4, 0, 513).replace(b"", b"")
    arg = struct.pack(">I", 0x40 | 0x2 | 0x800) + struct.pack(">HH", 4, 0) + b"rpm\x00" + struct.pack(">H", 513)
    ext = bytes([(4 << 4) | 1, 1]) + b"APP1" + b"CTX1"
    std_len = 4 + len(ext) + len(arg)
    big = _storage() + struct.pack(">BBH", 0x01 | 0x02 | 0x20, 0, std_len) + ext + arg
    # Non-verbose message without extended header.
    nv_payload = struct.pack("<I", 1234) + b"\xaa\xbb"
    nv = _storage(b"ECU2") + struct.pack(">BBH", 0x20, 1, 4 + len(nv_payload)) + nv_payload
    p = tmp_path / "b.dlt"
    p.write_bytes(big + b"\x00garbage" + nv)
    out = list(iter_dlt(p))
    assert out[0].message == "513" and out[0].app == "APP1" and out[0].level == "info"
    assert out[1].message == "[non-verbose id=1234] aabb" and out[1].ecu == "ECU2"


def test_dlt_record_too_short_for_its_header_is_skipped(tmp_path: Path) -> None:
    # Flags announce ECU id, session id and timestamp (12 bytes) but the length leaves room for none.
    bad = _storage() + struct.pack(">BBH", 0x04 | 0x08 | 0x10 | 0x20, 0, 4)
    good = _storage(b"ECU2") + struct.pack(">BBH", 0x20, 1, 6) + b"\xaa\xbb"
    p = tmp_path / "c.dlt"
    p.write_bytes(bad + good)
    out = list(iter_dlt(p))
    assert [(m.ecu, m.message) for m in out] == [("ECU2", "aabb")]


def test_dlt_gz_is_unzipped(tmp_path: Path) -> None:
    rec = _storage() + struct.pack(">BBH", 0x20, 0, 6) + b"\x01\x02"
    p = tmp_path / "d.dlt.gz"
    p.write_bytes(gzip.compress(rec))
    assert [m.message for m in iter_dlt(p)] == ["0102"]


def test_unsupported_argument_is_marked() -> None:
    payload = struct.pack("<I", 0x100 | 0x43) + b"\x00" * 8
    assert decode_verbose(payload, 1, False) == "<undecoded>"


def test_candump_reader() -> None:
    text = (
        "(1799049600.100000) can0 101#0011223344556677\n"
        "(1799049600.200000) can0 18FF0001#AABB\n"
        "(1799049600.300000) can1 123#R\n"
        "junk line\n"
    )
    frames = list(iter_candump(io.StringIO(text)))
    assert [f.can_id for f in frames] == [0x101, 0x18FF0001, 0x123]
    assert frames[1].extended and not frames[0].extended
    assert frames[0].data == bytes.fromhex("0011223344556677") and frames[2].data == b""
    assert frames[0].index == 1 and looks_like_candump(text.splitlines()[0])
    assert not looks_like_candump("2027-01-04 08:00:00 INFO hello")


def test_asc_reader_absolute_and_relative() -> None:
    absolute = (
        "date Mon Jan 04 08:00:00.000 am 2027\nbase hex  timestamps absolute\n"
        "   0.000000 Start of measurement\n"
        "   0.010000 1  101             Rx   d 2 01 02\n"
        "   0.020000 1  1ABCDEFx        Rx   d 1 FF\n"
    )
    frames = list(iter_asc(io.StringIO(absolute)))
    base = parse_asc_date("Mon Jan 04 08:00:00.000 am 2027")
    assert base is not None
    assert [round(f.time - base, 3) for f in frames] == [0.01, 0.02]
    assert frames[1].extended and frames[1].can_id == 0x1ABCDEF and frames[0].data == b"\x01\x02"
    shifted = list(iter_asc(io.StringIO(absolute), tz_offset_hours=5.5))
    assert round(frames[0].time - shifted[0].time) == 5.5 * 3600
    relative = absolute.replace("absolute", "relative")
    rel = list(iter_asc(io.StringIO(relative)))
    assert round(rel[1].time - base, 3) == 0.03


def test_text_formats() -> None:
    r = parse_line("01-04 08:00:00.123  1234  1250 E AudioFlinger: underrun on stream 3", 1, 2027)
    assert r and r.fmt == "logcat" and r.level == "error" and r.app == "AudioFlinger" and r.ctx == "1234/1250"
    assert r.time is not None
    r = parse_line("Jan  4 08:00:01 hu01 navd[311]: route error: no GNSS", 2, 2027)
    assert r and r.fmt == "syslog" and r.app == "navd" and r.ctx == "311" and r.level == "error"
    r = parse_line("2027-01-04T08:00:02.5+05:30 WARN [media] buffer low", 3, 2027)
    assert r and r.fmt == "iso" and r.level == "warn" and r.app == "media"
    r2 = parse_line("2027-01-04T02:30:02.5Z WARN [media] buffer low", 3, 2027)
    assert r2 and r.time == r2.time
    r = parse_line("2027-01-04 08:00:03,250 ERROR updater: flash failed", 4, 2027, tz_offset_hours=0)
    assert r and r.level == "error" and r.app == "updater" and r.message == "flash failed"
    r = parse_line("something FATAL happened", 5, 2027)
    assert r and r.fmt == "plain" and r.time is None and r.level == "fatal"
    assert parse_line("   \n", 6, 2027) is None
    assert parse_line("02-30 08:00:00.123  1  1 I T: bad date", 7, 2027).time is None  # type: ignore[union-attr]
