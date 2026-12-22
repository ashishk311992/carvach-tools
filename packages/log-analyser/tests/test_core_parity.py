# Copyright 2026 CarVach
# SPDX-License-Identifier: Apache-2.0
"""The Rust reader (carvach-log-core) must give exactly the table the Python reader gives.

Skipped when the Rust module is not installed. Covers awkward candump lines, gzip,
universal newlines, both byte orders, signed and 64-bit signals, CAN FD frames longer
than 8 bytes, truncated frames, and the messages left to cantools (multiplexed, float).
"""

from __future__ import annotations

import gzip
import random
import struct
from pathlib import Path

import cantools
import polars as pl
import pytest

from carvach_log_analyser.ingest import ingest, rust_core

pytestmark = pytest.mark.skipif(rust_core() is None, reason="carvach-log-core is not installed")

DBC = """VERSION ""
NS_ :
BS_:
BU_: ECU
BO_ 256 LeMsg: 8 ECU
 SG_ LeU16 : 0|16@1+ (0.5,10) [0|0] "" ECU
 SG_ LeS12 : 16|12@1- (1,0) [0|0] "" ECU
 SG_ Shared : 32|8@1+ (1,0) [0|0] "" ECU
BO_ 512 BeMsg: 8 ECU
 SG_ BeU16 : 7|16@0+ (0.1,0) [0|0] "" ECU
 SG_ BeS10 : 21|10@0- (2,-5) [0|0] "" ECU
 SG_ BeU3 : 34|3@0+ (1,0) [0|0] "" ECU
BO_ 768 FdMsg: 16 ECU
 SG_ FdLe : 64|16@1+ (1,0) [0|0] "" ECU
 SG_ FdBe : 103|16@0- (1,0) [0|0] "" ECU
 SG_ Shared : 120|8@1+ (1,0) [0|0] "" ECU
BO_ 1024 MuxMsg: 8 ECU
 SG_ Mode M : 0|8@1+ (1,0) [0|0] "" ECU
 SG_ MuxA m0 : 8|16@1+ (1,0) [0|0] "" ECU
 SG_ MuxB m1 : 8|16@1- (1,0) [0|0] "" ECU
BO_ 1280 FloatMsg: 8 ECU
 SG_ F32 : 0|32@1- (1,0) [0|0] "" ECU
BO_ 2147485696 ExtMsg: 8 ECU
 SG_ Full64 : 0|64@1+ (1,0) [0|0] "" ECU
 SG_ Signed64 : 0|64@1- (1,0) [0|0] "" ECU
SIG_VALTYPE_ 1280 F32 : 1;
"""

AWKWARD_LINES = [
    "(1700000000.000001) can0 100#0102030405060708",
    "  (1700000000.000002)  can0\t100#0102  ",  # short frame: some signals truncated
    "(1700000000.1234567) can1 200#FFEEDDCCBBAA9988",  # 7 decimals: rounding
    "(1700000000.5) can0 200#R",
    "(1700000000.6) can0 200#R8",
    "(1700000000.7) can0 300##1000102030405060708090A0B0C0D0E0F",
    "(1700000000.8) can0 300##0",
    "(1700000000.9) can0 100#ABC",  # odd length: empty payload
    "(1700000001.0) can0 100#",
    "(1700000001.1) can0 00000800#FFFFFFFFFFFFFFFF",
    "(1700000001.2) can0 00000800#0000000000000080",
    "(1700000001.3) can0 400#0034120000000000",
    "(1700000001.4) can0 400#01FFFF0000000000",
    "(1700000001.5) can0 500#0000C03F00000000",
    "(1700000001.6) can0 7FF#11",  # not in the DBC
    "(1) can0 100#00",  # no fraction: not a frame
    "(1700000001.7) can0 123456789#00",
    "(1700000001.8) can0 100#R12",
    "(1700000001.9) can0 100#00 11",
    "garbage line",
    "",
]


def _ingest_both(paths: list[Path], dbc: Path, monkeypatch: pytest.MonkeyPatch) -> tuple[pl.DataFrame, pl.DataFrame]:
    monkeypatch.setenv("CVLOG_PURE_PYTHON", "1")
    pure = ingest(paths, [dbc]).events
    monkeypatch.delenv("CVLOG_PURE_PYTHON")
    fast = ingest(paths, [dbc]).events
    return pure, fast


@pytest.fixture
def dbc_file(tmp_path: Path) -> Path:
    p = tmp_path / "parity.dbc"
    p.write_text(DBC, encoding="utf-8")
    return p


def test_awkward_lines_match(tmp_path: Path, dbc_file: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    logs = tmp_path / "logs"
    logs.mkdir()
    text = "\n".join(AWKWARD_LINES)
    (logs / "lf.log").write_text(text + "\n", encoding="utf-8")
    (logs / "crlf.log").write_bytes(text.replace("\n", "\r\n").encode())
    (logs / "cr.log").write_bytes(text.replace("\n", "\r").encode())
    with gzip.open(logs / "zipped.log.gz", "wt", encoding="utf-8") as fh:
        fh.write(text)
    pure, fast = _ingest_both([logs], dbc_file, monkeypatch)
    assert pure.height == 4 * 15
    assert pure.schema == fast.schema
    assert pure.equals(fast)


def test_random_frames_match_python_and_cantools(
    tmp_path: Path, dbc_file: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    rng = random.Random(1)
    ids = {0x100: 8, 0x200: 8, 0x300: 16, 0x400: 8, 0x500: 8, 0x800: 8}
    lines = []
    for i in range(5000):
        fid = rng.choice(list(ids))
        size = ids[fid] if rng.random() > 0.1 else rng.randrange(0, ids[fid])
        data = bytes(rng.randrange(256) for _ in range(size))
        cid = f"{fid:08X}" if fid == 0x800 else f"{fid:03X}"
        sep = "##1" if fid == 0x300 else "#"
        lines.append(f"({1_700_000_000 + i / 1000:.6f}) can0 {cid}{sep}{data.hex()}")
    log = tmp_path / "random.log"
    log.write_text("\n".join(lines) + "\n", encoding="utf-8")
    pure, fast = _ingest_both([log], dbc_file, monkeypatch)
    assert pure.equals(fast)

    # Spot-check the Rust output against cantools itself, full frames only.
    db = cantools.database.load_file(str(dbc_file), strict=False)
    checked = 0
    for row in fast.filter(pl.col("can_id").is_in([0x100, 0x200, 0x300])).head(500).iter_rows(named=True):
        data = bytes.fromhex(row["message"])
        msg = db.get_message_by_frame_id(row["can_id"])
        if len(data) < msg.length:
            continue
        expected = msg.decode(data, decode_choices=False)
        for name, value in expected.items():
            assert row["signals"][name] == pytest.approx(float(value), rel=0, abs=1e-9), (name, row["message"])
        checked += 1
    assert checked > 200


# --- DLT -------------------------------------------------------------------------------


def _dlt_arg(rng: random.Random, e: str) -> bytes:
    """One verbose argument of a random type, sometimes with a name, sometimes broken."""
    vari = 0x800 if rng.random() < 0.2 else 0
    name = struct.pack(e + "H", 3) + b"ab\x00" if vari else b""
    kind = rng.randrange(12)
    if kind == 0:  # string, utf-8 or latin-1, maybe invalid utf-8, maybe NUL padded
        enc = (1 << 15) if rng.random() < 0.5 else 0
        text = bytes(rng.randrange(256) for _ in range(rng.randrange(12))) + b"\x00" * rng.randrange(3)
        return struct.pack(e + "IH", 0x200 | enc | vari, len(text)) + name + text
    if kind == 1:  # raw
        raw = bytes(rng.randrange(256) for _ in range(rng.randrange(8)))
        return struct.pack(e + "IH", 0x400 | vari, len(raw)) + name + raw
    if kind == 2:  # bool
        bname = struct.pack(e + "H", 2) + b"b\x00" if vari else b""
        return struct.pack(e + "I", 0x10 | 1 | vari) + bname + bytes([rng.choice([0, 1, 7])])
    if kind in (3, 4):  # signed / unsigned, 1 to 16 bytes
        tyle = rng.randrange(1, 6)
        size = {1: 1, 2: 2, 3: 4, 4: 8, 5: 16}[tyle]
        flag = 0x20 if kind == 3 else 0x40
        unit = struct.pack(e + "HH", 2, 2) + b"n\x00u\x00" if vari else b""
        return struct.pack(e + "I", flag | tyle | vari) + unit + bytes(rng.randrange(256) for _ in range(size))
    if kind == 5:  # float32 / float64 from random bits or ordinary values
        tyle = rng.choice([3, 4])
        fmt = "f" if tyle == 3 else "d"
        if rng.random() < 0.5:
            val = struct.pack(e + fmt, rng.uniform(-1e7, 1e7) * 10 ** rng.randint(-8, 8))
        else:
            val = bytes(rng.randrange(256) for _ in range(4 if tyle == 3 else 8))
        unit = struct.pack(e + "HH", 2, 2) + b"n\x00u\x00" if vari else b""
        return struct.pack(e + "I", 0x80 | tyle | vari) + unit + val
    if kind == 6:  # unsupported (array, fixed point) or unknown types
        return struct.pack(e + "I", rng.choice([0x100, 0x1000, 0x4000, 0x0, 0x40 | 7, 0x80 | 2]))
    if kind == 7:  # truncated argument
        return struct.pack(e + "IH", 0x200, 50) + b"short"
    return struct.pack(e + "I", 0x40 | 3) + struct.pack(e + "I", rng.randrange(2**32))


def _dlt_record(rng: random.Random) -> bytes:
    htyp = rng.randrange(32) | 0x20  # version bits set, as real loggers do
    big = bool(htyp & 0x02)
    e = ">" if big else "<"
    hdr = b""
    if htyp & 0x04:
        hdr += rng.choice([b"ECU2", b"E\x00\x00\x00", b"\x00\x00\x00\x00", b"\xe9CU\x00"])
    if htyp & 0x08:
        hdr += struct.pack(">I", rng.randrange(2**32))
    if htyp & 0x10:
        hdr += struct.pack(">I", rng.randrange(2**32))
    body = b""
    if htyp & 0x01:
        verbose = rng.random() < 0.8
        msin = (rng.randrange(16) << 4) | (rng.choice([0, 0, 0, 1, 2, 3, 5]) << 1) | int(verbose)
        n_args = rng.randrange(0, 6)
        body = bytes([msin, n_args]) + rng.choice([b"APP1", b"A\x00\x00\x00", b"\xffPP\x00"]) + b"CTX1"
        if verbose:
            body += b"".join(_dlt_arg(rng, e) for _ in range(n_args))
        else:
            body += bytes(rng.randrange(256) for _ in range(rng.randrange(10)))
    else:
        body = bytes(rng.randrange(256) for _ in range(rng.randrange(10)))
    length = 4 + len(hdr) + len(body)
    if rng.random() < 0.01:
        length = rng.randrange(0, 12)  # corrupt length
    storage = b"DLT\x01" + struct.pack("<Ii", rng.randrange(2**32), rng.randrange(-(2**31), 2**31)) + b"ECU1"
    return storage + struct.pack(">BBH", htyp, 0, length) + hdr + body


def _dlt_bytes(rng: random.Random, n: int) -> bytes:
    out = bytearray()
    for _ in range(n):
        if rng.random() < 0.01:
            out += bytes(rng.randrange(256) for _ in range(rng.randrange(1, 30)))  # junk between records
        out += _dlt_record(rng)
    return bytes(out) + b"DLT\x01\x00\x00"  # truncated tail


def test_dlt_matches_python(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    rng = random.Random(5)
    logs = tmp_path / "dlt"
    logs.mkdir()
    (logs / "small.dlt").write_bytes(_dlt_bytes(rng, 3000))
    (logs / "zipped.dlt.gz").write_bytes(gzip.compress(_dlt_bytes(rng, 2000)))
    (logs / "empty.dlt").write_bytes(b"")
    (logs / "junk.dlt").write_bytes(b"no dlt here at all")
    # Large enough that the Rust reader splits it over several threads.
    (logs / "large.dlt").write_bytes(_dlt_bytes(rng, 120_000))
    monkeypatch.setenv("CVLOG_PURE_PYTHON", "1")
    pure = ingest([logs]).events
    monkeypatch.delenv("CVLOG_PURE_PYTHON")
    fast = ingest([logs]).events
    assert pure.height > 120_000
    assert pure.filter(pl.col("source_file") == "zipped.dlt.gz").height > 1900
    assert pure.schema == fast.schema
    assert pure.equals(fast)
    for text in ("<undecoded>", "true", "e+", "[non-verbose id="):
        assert fast["message"].str.contains(text, literal=True).any(), text
