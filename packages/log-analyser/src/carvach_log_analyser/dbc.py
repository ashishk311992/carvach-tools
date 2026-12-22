# Copyright 2026 CarVach
# SPDX-License-Identifier: Apache-2.0
"""DBC handling: load databases and decode many frames at once.

Little-endian, non-multiplexed signals are decoded with numpy in one pass per
frame id. Anything else (big-endian, multiplexed, floats) falls back to cantools
frame by frame. Tests check both paths against cantools.
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Any

import cantools
import numpy as np


@dataclass
class SignalInfo:
    name: str
    message: str
    frame_id: int
    minimum: float | None
    maximum: float | None
    unit: str


class DbcSet:
    """One or more DBC files merged into a frame-id lookup."""

    def __init__(self, paths: list[str | Path] | None = None) -> None:
        self.messages: dict[int, Any] = {}
        self.paths = [str(p) for p in (paths or [])]
        self._core_layouts: (
            tuple[list[tuple[int, list[tuple[str, int, int, bool, bool, float, float]]]], set[int]] | None
        ) = None
        for p in self.paths:
            db = cantools.database.load_file(str(p), strict=False)
            if not isinstance(db, cantools.database.can.Database):
                raise ValueError(f"{p} is not a CAN database")
            for msg in db.messages:
                self.messages.setdefault(int(msg.frame_id), msg)

    def __bool__(self) -> bool:
        return bool(self.messages)

    def message_name(self, frame_id: int) -> str | None:
        msg = self.messages.get(frame_id)
        return str(msg.name) if msg is not None else None

    def signal_info(self) -> dict[str, SignalInfo]:
        out: dict[str, SignalInfo] = {}
        for fid, msg in self.messages.items():
            for s in msg.signals:
                out.setdefault(
                    s.name,
                    SignalInfo(
                        s.name,
                        msg.name,
                        fid,
                        None if s.minimum is None else float(s.minimum),
                        None if s.maximum is None else float(s.maximum),
                        s.unit or "",
                    ),
                )
        return out

    def cycle_times(self) -> dict[int, float]:
        return {fid: float(m.cycle_time) / 1000.0 for fid, m in self.messages.items() if m.cycle_time}

    def core_layouts(self) -> tuple[list[tuple[int, list[tuple[str, int, int, bool, bool, float, float]]]], set[int]]:
        """Signal layouts for the Rust reader, and the frame ids it must leave to cantools.

        The Rust reader decodes integer signals of non-multiplexed messages, in either byte
        order and at any frame length. Multiplexed messages and float signals stay here.
        """
        if self._core_layouts is None:
            layouts: list[tuple[int, list[tuple[str, int, int, bool, bool, float, float]]]] = []
            fallback: set[int] = set()
            for fid, msg in self.messages.items():
                simple = not msg.is_multiplexed() and all(
                    not s.is_float and s.multiplexer_ids is None and 0 < s.length <= 64 for s in msg.signals
                )
                if not simple:
                    fallback.add(fid)
                    continue
                specs = [
                    (
                        str(s.name),
                        int(s.start),
                        int(s.length),
                        s.byte_order == "little_endian",
                        bool(s.is_signed),
                        float(s.scale),
                        float(s.offset),
                    )
                    for s in msg.signals
                ]
                layouts.append((fid, specs))
            self._core_layouts = (layouts, fallback)
        return self._core_layouts

    def decode_many(self, frame_id: int, payloads: list[bytes]) -> dict[str, np.ndarray]:
        """Decode payloads of one frame id into physical values per signal."""
        msg = self.messages.get(frame_id)
        n = len(payloads)
        if msg is None or n == 0:
            return {}
        fast = (
            all(s.byte_order == "little_endian" and not s.is_float and s.multiplexer_ids is None for s in msg.signals)
            and not msg.is_multiplexed()
            and msg.length <= 8
        )
        if fast:
            buf = np.zeros((n, 8), dtype=np.uint8)
            lengths = np.array([len(p) for p in payloads])
            flat = b"".join(p[:8].ljust(8, b"\x00") for p in payloads)
            buf[:] = np.frombuffer(flat, dtype=np.uint8).reshape(n, 8)
            word = buf.view("<u8").reshape(n)
            out: dict[str, np.ndarray] = {}
            for s in msg.signals:
                raw = (word >> np.uint64(s.start)) & np.uint64((1 << s.length) - 1)
                if s.is_signed:
                    vals = raw.astype(np.int64)
                    if s.length < 64:
                        sign = np.int64(1 << (s.length - 1))
                        vals = np.where(vals >= sign, vals - (np.int64(1) << np.int64(s.length)), vals)
                    phys = vals.astype(float) * float(s.scale) + float(s.offset)
                else:
                    # Straight from uint64: going through int64 would turn values >= 2**63 negative.
                    phys = raw.astype(float) * float(s.scale) + float(s.offset)
                short = lengths * 8 < s.start + s.length
                out[s.name] = np.where(short, np.nan, phys)
            return out
        cols: dict[str, list[float]] = {s.name: [] for s in msg.signals}
        for p in payloads:
            try:
                decoded = msg.decode(p, decode_choices=False, scaling=True, allow_truncated=True)
            except Exception:
                decoded = {}
            for name in cols:
                v = decoded.get(name)
                cols[name].append(float(v) if isinstance(v, (int, float)) else np.nan)
        return {k: np.array(v, dtype=float) for k, v in cols.items()}
