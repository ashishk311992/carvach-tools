# Copyright 2026 CarVach
# SPDX-License-Identifier: Apache-2.0
from __future__ import annotations

import gzip
from pathlib import Path

import polars as pl
import pytest

from carvach_log_analyser.ingest import detect_kind, discover, ingest
from carvach_log_analyser.schema import BASE_SCHEMA, read_events, write_events


def test_detect_kind(tmp_path: Path) -> None:
    (tmp_path / "a.log").write_text("(1.000000) can0 101#00\n")
    (tmp_path / "b.log").write_text("2027-01-04 08:00:00 INFO x\n")
    (tmp_path / "c.dlt").write_bytes(b"DLT\x01")
    (tmp_path / "d.parquet").write_bytes(b"PAR1")
    (tmp_path / "e.bin").write_bytes(b"DLT\x01rest")
    with gzip.open(tmp_path / "f.log.gz", "wt") as fh:
        fh.write("Jan  4 08:00:00 h app: hi\n")
    kinds = {p.name: detect_kind(p) for p in sorted(tmp_path.iterdir())}
    assert kinds == {
        "a.log": "candump",
        "b.log": "text",
        "c.dlt": "dlt",
        "d.parquet": None,
        "e.bin": "dlt",
        "f.log.gz": "text",
    }


def test_discover_roots(tmp_path: Path) -> None:
    (tmp_path / "x").mkdir()
    (tmp_path / "x" / "1.log").write_text("a")
    (tmp_path / "y.log").write_text("b")
    root, files = discover([tmp_path / "x"])
    assert root == (tmp_path / "x").resolve() and len(files) == 1
    root, files = discover([tmp_path / "x", tmp_path / "y.log"])
    assert root == tmp_path.resolve() and len(files) == 2
    with pytest.raises(FileNotFoundError):
        discover([tmp_path / "missing"])


def test_ingest_generated_run(faulty_events: Path) -> None:
    df, meta = read_events(faulty_events)
    assert set(BASE_SCHEMA) <= set(df.columns) and "signals" in df.columns
    assert set(df["source_type"].unique()) == {"can", "dlt"}
    can = df.filter(pl.col("source_type") == "can")
    assert can["signals"].struct.field("VehicleSpeed").drop_nulls().len() > 1000
    assert (
        df.filter(pl.col("source_type") == "dlt")["signals"].null_count()
        == df.filter(pl.col("source_type") == "dlt").height
    )
    assert meta["signals"]["LvBatteryVoltage"]["maximum"] == 20
    assert all(not f["error"] for f in meta["files"])


def test_ingest_text_gzip_and_bad_files(tmp_path: Path) -> None:
    with gzip.open(tmp_path / "hu.log.gz", "wt") as fh:
        fh.write("01-04 08:00:00.123  10  11 E Media: decoder crashed\n01-04 08:00:01.000  10  11 I Media: ok\n")
    (tmp_path / "broken.blf").write_bytes(b"not a blf file")
    res = ingest([tmp_path], year=2027)
    assert res.events.height == 2
    assert res.events["level"].to_list() == ["error", "info"]
    errors = [f for f in res.files if f.error]
    assert len(errors) == 1 and errors[0].path == "broken.blf"
    out = tmp_path / "ev.parquet"
    write_events(res.events, out, res.meta)
    df, meta = read_events(out)
    assert df.height == 2 and "signals" not in df.columns and meta["tool"] == "carvach-log-analyser"


def test_empty_ingest(tmp_path: Path) -> None:
    (tmp_path / "notes.md").write_text("# nothing")
    res = ingest([tmp_path])
    assert res.events.height == 0 and res.files == []


def test_read_events_rejects_other_parquet(tmp_path: Path) -> None:
    p = tmp_path / "x.parquet"
    pl.DataFrame({"a": [1]}).write_parquet(p)
    with pytest.raises(ValueError, match="not a cvlog event table"):
        read_events(p)


def test_ingest_blf_via_python_can(tmp_path: Path) -> None:
    import can

    from carvach_synthdata.canmap import demo_dbc_path

    p = tmp_path / "bench.blf"
    with can.BLFWriter(str(p)) as writer:
        for i in range(30):
            data = (i * 100).to_bytes(2, "little") + bytes(6)
            writer.on_message_received(
                can.Message(timestamp=1799049600 + i * 0.1, arbitration_id=0x101, data=data, is_extended_id=False)
            )
    res = ingest([p], [demo_dbc_path()])
    assert res.events.height == 30 and res.files[0].kind == "can-binary"
    speeds = res.events["signals"].struct.field("VehicleSpeed").to_list()
    assert speeds[:3] == [0.0, 1.0, 2.0]
    assert res.events["app"][0] == "VCU_VehicleStatus"
