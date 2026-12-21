# Copyright 2026 CarVach
# SPDX-License-Identifier: Apache-2.0
"""CAN log rendering: frames from drive segments, encoded with the demo DBC.

Frames are encoded with a vectorised packer for little-endian (Intel) signals,
which is what the demo DBC uses; tests check it against cantools byte for byte.
Output formats are candump ``-l`` text and Vector ASC text.
"""

from __future__ import annotations

import datetime as dt
from dataclasses import dataclass
from typing import TYPE_CHECKING, TextIO

import cantools
import numpy as np

from carvach_synthdata.canmap import CAN_SIGNALS, DTC_FRAME_ID
from carvach_synthdata.dtc import encode_dtc
from carvach_synthdata.physics import KEY_ON_S

if TYPE_CHECKING:
    from cantools.database.can import Database, Message

    from carvach_synthdata.simulate import Segment


@dataclass
class FrameBlock:
    """Frames of one message type: times and raw 8-byte payloads."""

    frame_id: int
    times: np.ndarray
    data: np.ndarray  # (n, dlc) uint8


def load_db(path: str) -> Database:
    db = cantools.database.load_file(path)
    assert isinstance(db, cantools.database.can.Database)
    return db


def _ffill(values: np.ndarray) -> np.ndarray:
    out = values.astype(float).copy()
    mask = np.isnan(out)
    if not mask.any():
        return out
    idx = np.where(~mask, np.arange(len(out)), 0)
    np.maximum.accumulate(idx, out=idx)
    out = out[idx]
    if np.isnan(out[0]):
        first = np.flatnonzero(~np.isnan(out))
        out[np.isnan(out)] = out[first[0]] if len(first) else 0.0
    return out


def pack_frames(message: Message, values: dict[str, np.ndarray], n: int) -> np.ndarray:
    """Vectorised encode of ``n`` frames. Signals must be little-endian."""
    word = np.zeros(n, dtype=np.uint64)
    for sig in message.signals:
        if sig.byte_order != "little_endian":
            raise NotImplementedError("vectorised packer handles little-endian signals only")
        phys = np.asarray(values.get(sig.name, np.zeros(n)), dtype=float)
        raw = np.round((phys - sig.offset) / sig.scale)
        if sig.is_signed:
            lo, hi = -(1 << (sig.length - 1)), (1 << (sig.length - 1)) - 1
        else:
            lo, hi = 0, (1 << sig.length) - 1
        raw = np.clip(np.nan_to_num(raw, nan=hi), lo, hi).astype(np.int64)
        mask = (1 << sig.length) - 1
        word |= (raw.astype(np.uint64) & np.uint64(mask)) << np.uint64(sig.start)
    as_bytes = word.astype("<u8").view(np.uint8).reshape(n, 8)
    return as_bytes[:, : message.length].copy()


def render_segment(db: Database, seg: Segment, rng: np.random.Generator) -> list[FrameBlock]:
    """All CAN frames for one drive segment."""
    sig = seg.signals
    t = sig["t"]
    t0, t1 = float(t[0]), float(t[-1])
    blocks: list[FrameBlock] = []
    for fid, mapping in CAN_SIGNALS.items():
        msg = db.get_message_by_frame_id(fid)
        cycle = (msg.cycle_time or 100) / 1000.0
        times = t0 + rng.uniform(0, cycle) + np.arange(0.0, t1 - t0, cycle)
        times = times + rng.normal(0, 0.0002, len(times))
        keep = np.ones(len(times), dtype=bool)
        for g0, g1, label in seg.can_gaps:
            if label == "bus" or int(label, 16) == fid:
                keep &= ~((times >= g0) & (times <= g1))
        idx_all = np.arange(len(times))
        times = times[keep]
        if len(times) == 0:
            continue
        values: dict[str, np.ndarray] = {}
        for sig_name, col in mapping:
            if col == "vehicle_mode":
                values[sig_name] = np.where(times - t0 < KEY_ON_S, 1.0, 2.0)
            elif col == "alive_counter":
                values[sig_name] = (idx_all[keep] % 16).astype(float)
            else:
                values[sig_name] = np.interp(times, t, _ffill(sig[col]))
        if fid == 0x102:
            for d0, d1, wheel in seg.dropouts:
                inside = (times >= d0) & (times <= d1)
                values[f"WheelSpeed{wheel}"] = np.where(inside, np.nan, values[f"WheelSpeed{wheel}"])
        blocks.append(FrameBlock(fid, times, pack_frames(msg, values, len(times))))
    if seg.dtcs:
        msg = db.get_message_by_frame_id(DTC_FRAME_ID)
        times = np.array([d[0] for d in seg.dtcs])
        codes = np.array([float(encode_dtc(d[1])) for d in seg.dtcs])
        data = pack_frames(msg, {"DtcCode": codes, "DtcStatus": np.full(len(times), 0x2F)}, len(times))
        blocks.append(FrameBlock(DTC_FRAME_ID, times, data))
    return blocks


def merge_blocks(blocks: list[FrameBlock]) -> tuple[np.ndarray, np.ndarray, list[bytes]]:
    """Merge blocks into time order: (times, frame ids, payloads)."""
    if not blocks:
        return np.zeros(0), np.zeros(0, dtype=np.int64), []
    times = np.concatenate([b.times for b in blocks])
    ids = np.concatenate([np.full(len(b.times), b.frame_id) for b in blocks])
    payloads = [bytes(row) for b in blocks for row in b.data]
    order = np.argsort(times, kind="stable")
    return times[order], ids[order], [payloads[i] for i in order]


def write_candump(fh: TextIO, times: np.ndarray, ids: np.ndarray, payloads: list[bytes], channel: str = "can0") -> None:
    for t, fid, data in zip(times, ids, payloads, strict=True):
        fh.write(f"({t:.6f}) {channel} {int(fid):03X}#{data.hex().upper()}\n")


def _asc_date(ts: float) -> str:
    d = dt.datetime.fromtimestamp(ts, tz=dt.UTC)
    ampm = "am" if d.hour < 12 else "pm"
    hour12 = d.hour % 12 or 12
    return f"{d:%a %b %d} {hour12:02d}:{d:%M:%S}.{d.microsecond // 1000:03d} {ampm} {d.year}"


def write_asc(fh: TextIO, times: np.ndarray, ids: np.ndarray, payloads: list[bytes]) -> None:
    """Vector ASC text. The header date is UTC; frame times are relative to it."""
    start = float(times[0]) if len(times) else 0.0
    date = _asc_date(start)
    fh.write(f"date {date}\n")
    fh.write("base hex  timestamps absolute\n")
    fh.write("internal events logged\n")
    fh.write("// version 9.0.0\n")
    fh.write("// generated by carvach-synthdata; times are UTC\n")
    fh.write(f"Begin Triggerblock {date}\n")
    fh.write("   0.000000 Start of measurement\n")
    for t, fid, data in zip(times, ids, payloads, strict=True):
        hexdata = " ".join(f"{b:02X}" for b in data)
        fh.write(f"{t - start:11.6f} 1  {int(fid):<15X} Rx   d {len(data)} {hexdata}\n")
    fh.write("End TriggerBlock\n")
