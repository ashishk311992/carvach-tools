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
