# Copyright 2026 CarVach
# SPDX-License-Identifier: Apache-2.0
"""Demo diagnostic trouble code (DTC) catalogue and 2-byte DTC encoding.

The encoding follows the public SAE J2012 / ISO 15031-6 layout: two bits for the
system letter (P, C, B, U), then the remaining four characters as hex digits.
P0562 is the generic code for low system voltage. The other codes sit in the
manufacturer-specific ranges and are invented for this demo.
"""

from __future__ import annotations

SYSTEM_LETTERS = "PCBU"

CATALOGUE: dict[str, str] = {
    "P0562": "System voltage low",
    "C1B01": "Brake pad wear limit reached (demo code)",
    "P1A10": "Battery cell voltage deviation (demo code)",
    "C1A20": "Wheel speed sensor signal invalid (demo code)",
}


def encode_dtc(code: str, failure_type: int = 0) -> int:
    """Pack a 5-character DTC and a failure-type byte into a 24-bit integer."""
    code = code.strip().upper()
    if len(code) != 5 or code[0] not in SYSTEM_LETTERS:
        raise ValueError(f"not a DTC: {code!r}")
    system = SYSTEM_LETTERS.index(code[0])
    first = int(code[1], 16)
    if first > 3:
        raise ValueError(f"second DTC character must be 0-3: {code!r}")
    rest = int(code[2:], 16)
    value16 = (system << 14) | (first << 12) | rest
    return (value16 << 8) | (failure_type & 0xFF)


def decode_dtc(value: int) -> str:
    """Inverse of :func:`encode_dtc`, ignoring the failure-type byte."""
    value16 = (int(value) >> 8) & 0xFFFF
    system = SYSTEM_LETTERS[(value16 >> 14) & 0x3]
    first = (value16 >> 12) & 0x3
    return f"{system}{first}{value16 & 0xFFF:03X}"
