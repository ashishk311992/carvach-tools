# Copyright 2026 CarVach
# SPDX-License-Identifier: Apache-2.0
"""Binary CAN logs (BLF, TRC, MF4) through python-can's log readers.

python-can (LGPL-3.0) is used unmodified as a library. MF4 additionally needs
asammdf, available through the ``mf4`` extra.
"""

from __future__ import annotations

from collections.abc import Iterator
from pathlib import Path

from carvach_log_analyser.formats.can_text import CanFrame


def iter_pycan(path: str | Path) -> Iterator[CanFrame]:
    import can  # imported lazily: only needed for binary formats

    for i, msg in enumerate(can.LogReader(str(path)), 1):
        if msg.is_error_frame or msg.is_remote_frame:
            continue
        yield CanFrame(
            index=i,
            time=float(msg.timestamp),
            channel=str(msg.channel if msg.channel is not None else ""),
            can_id=int(msg.arbitration_id),
            extended=bool(msg.is_extended_id),
            data=bytes(msg.data),
        )
