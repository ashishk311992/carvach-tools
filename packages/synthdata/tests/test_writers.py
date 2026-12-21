# Copyright 2026 CarVach
# SPDX-License-Identifier: Apache-2.0
from __future__ import annotations

import io
import struct

import cantools
import numpy as np
import pytest

from carvach_synthdata.canmap import CAN_SIGNALS, demo_dbc_path
from carvach_synthdata.writers.can import pack_frames, write_asc, write_candump
from carvach_synthdata.writers.dlt import DltRecord, encode_arg, encode_record

DB = cantools.database.load_file(str(demo_dbc_path()))


@pytest.mark.parametrize("frame_id", [*CAN_SIGNALS, 0x601])
def test_vectorised_packer_matches_cantools(frame_id: int) -> None:
    msg = DB.get_message_by_frame_id(frame_id)
    rng = np.random.default_rng(frame_id)
    n = 50
    values = {s.name: np.round(rng.uniform(s.minimum, s.maximum, n) / s.scale) * s.scale for s in msg.signals}
    packed = pack_frames(msg, values, n)
    for i in range(n):
        expected = msg.encode({k: float(v[i]) for k, v in values.items()}, strict=False)
        assert bytes(packed[i]) == expected


def test_nan_encodes_as_invalid_all_ones() -> None:
    msg = DB.get_message_by_frame_id(0x102)
    vals = {
        "WheelSpeedFL": np.array([np.nan]),
        "WheelSpeedFR": np.array([1.0]),
        "WheelSpeedRL": np.array([1.0]),
        "WheelSpeedRR": np.array([1.0]),
    }
    assert bytes(pack_frames(msg, vals, 1)[0])[:2] == b"\xff\xff"


def test_candump_and_asc_format() -> None:
    times = np.array([1799049587.5, 1799049587.6])
    ids = np.array([0x101, 0x302])
    data = [bytes(range(8)), b"\xaa" * 8]
    fh = io.StringIO()
    write_candump(fh, times, ids, data)
    assert fh.getvalue().splitlines() == [
        "(1799049587.500000) can0 101#0001020304050607",
        "(1799049587.600000) can0 302#AAAAAAAAAAAAAAAA",
    ]
    fh = io.StringIO()
    write_asc(fh, times, ids, data)
    lines = fh.getvalue().splitlines()
    assert lines[0].startswith("date ") and lines[-1] == "End TriggerBlock"
    assert "302             Rx   d 8 AA AA AA AA AA AA AA AA" in lines[-2]


def test_dlt_record_layout() -> None:
    rec = DltRecord(1799049587.25, 12.5, "HU01", "MEDI", "PLAY", "warn", ("Track changed id", 42, -3, 1.5, True))
    raw = encode_record(rec, counter=7)
    assert raw[:4] == b"DLT\x01"
    sec, usec = struct.unpack("<Ii", raw[4:12])
    assert (sec, usec) == (1799049587, 250000) and raw[12:16] == b"HU01"
    htyp, mcnt, length = struct.unpack(">BBH", raw[16:20])
    assert htyp == 0x3D and mcnt == 7 and length == len(raw) - 16
    _session, ticks = struct.unpack(">II", raw[24:32])
    assert ticks == 125000
    msin, noar = raw[32], raw[33]
    assert msin >> 4 == 3 and msin & 1 == 1 and noar == 5
    assert raw[34:38] == b"MEDI" and raw[38:42] == b"PLAY"


def test_dlt_arg_types() -> None:
    assert encode_arg("ab") == struct.pack("<IH", 0x200 | 0x8000, 3) + b"ab\x00"
    assert encode_arg(5) == struct.pack("<II", 0x43, 5)
    assert encode_arg(-5) == struct.pack("<Ii", 0x23, -5)
    assert encode_arg(True) == struct.pack("<IB", 0x11, 1)
    assert encode_arg(2.5) == struct.pack("<Id", 0x84, 2.5)
