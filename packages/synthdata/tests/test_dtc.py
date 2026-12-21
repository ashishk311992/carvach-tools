# Copyright 2026 CarVach
# SPDX-License-Identifier: Apache-2.0
from __future__ import annotations

import pytest

from carvach_synthdata.dtc import CATALOGUE, decode_dtc, encode_dtc


def test_known_encoding() -> None:
    assert encode_dtc("P0562") == 0x056200
    assert encode_dtc("C1B01", failure_type=0x13) == 0x5B0113
    assert encode_dtc("U0100") == 0xC10000


@pytest.mark.parametrize("code", sorted(CATALOGUE))
def test_roundtrip(code: str) -> None:
    assert decode_dtc(encode_dtc(code, 0x2F)) == code


@pytest.mark.parametrize("bad", ["X0562", "P062", "P4562", ""])
def test_rejects_bad_codes(bad: str) -> None:
    with pytest.raises(ValueError):
        encode_dtc(bad)
