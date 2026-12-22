# Copyright 2026 CarVach
# SPDX-License-Identifier: Apache-2.0
from __future__ import annotations

from pathlib import Path

import numpy as np
import pytest

from carvach_log_analyser.dbc import DbcSet
from carvach_synthdata.canmap import demo_dbc_path

BIG_ENDIAN_DBC = """VERSION ""
NS_ :
BS_:
BU_: A
BO_ 1792 Test_BigEndian: 8 A
 SG_ Motorola : 7|16@0- (0.5,-10) [-100|100] "u" A
 SG_ Flag : 23|1@0+ (1,0) [0|1] "" A
"""


@pytest.fixture(scope="module")
def demo() -> DbcSet:
    return DbcSet([demo_dbc_path()])


def test_vectorised_decode_matches_cantools(demo: DbcSet) -> None:
    rng = np.random.default_rng(0)
    for fid, msg in demo.messages.items():
        payloads = [bytes(rng.integers(0, 256, msg.length, dtype=np.uint8)) for _ in range(40)]
        got = demo.decode_many(fid, payloads)
        for i, p in enumerate(payloads):
            exp = msg.decode(p, decode_choices=False)
            for name, value in exp.items():
                assert got[name][i] == pytest.approx(float(value)), (msg.name, name)


def test_short_frames_give_nan(demo: DbcSet) -> None:
    got = demo.decode_many(0x101, [b"\x10\x27"])
    assert got["VehicleSpeed"][0] == pytest.approx(100.0)
    assert np.isnan(got["BrakePedalPos"][0])


def test_fallback_path_for_big_endian(tmp_path: Path) -> None:
    p = tmp_path / "be.dbc"
    p.write_text(BIG_ENDIAN_DBC)
    dbc = DbcSet([p])
    msg = dbc.messages[1792]
    data = msg.encode({"Motorola": 12.5, "Flag": 1})
    got = dbc.decode_many(1792, [data, b"\x00"])
    assert got["Motorola"][0] == pytest.approx(12.5) and got["Flag"][0] == 1
    assert dbc.decode_many(0x7FF, [data]) == {}


def test_metadata(demo: DbcSet) -> None:
    info = demo.signal_info()
    assert info["WheelSpeedFL"].maximum == 300 and info["WheelSpeedFL"].unit == "km/h"
    assert demo.cycle_times()[0x101] == pytest.approx(0.1)
    assert demo.message_name(0x301) == "BMS_PackStatus" and demo.message_name(0x7FF) is None
    assert not DbcSet([])


def test_unsigned_64_bit_signal_stays_positive(tmp_path: Path) -> None:
    import cantools

    dbc = tmp_path / "wide.dbc"
    dbc.write_text(
        'VERSION ""\nNS_ :\nBS_:\nBU_: ECU\nBO_ 100 Wide: 8 ECU\n SG_ Full64 : 0|64@1+ (1,0) [0|0] "" ECU\n',
        encoding="utf-8",
    )
    payload = bytes.fromhex("0000000000000080")
    got = DbcSet([dbc]).decode_many(100, [payload])["Full64"][0]
    expected = cantools.database.load_file(str(dbc)).decode_message(100, payload)["Full64"]
    assert got == float(expected) == 2.0**63
