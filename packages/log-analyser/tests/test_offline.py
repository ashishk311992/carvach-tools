# Copyright 2026 CarVach
# SPDX-License-Identifier: Apache-2.0
"""Ground rule: the open-source tools make no network calls (ADR 0009)."""

from __future__ import annotations

import socket
from pathlib import Path
from typing import Any

import pytest
from typer.testing import CliRunner

from carvach_log_analyser.cli import app as cvlog
from carvach_synthdata.cli import app as cvsynth


@pytest.fixture
def no_network(monkeypatch: pytest.MonkeyPatch) -> None:
    def refuse(*args: Any, **kwargs: Any) -> None:
        raise AssertionError(f"network access attempted: {args!r}")

    monkeypatch.setattr(socket.socket, "connect", refuse)
    monkeypatch.setattr(socket.socket, "connect_ex", refuse)
    monkeypatch.setattr(socket, "create_connection", refuse)
    monkeypatch.setattr(socket, "getaddrinfo", refuse)


def test_full_workflow_without_network(no_network: None, tmp_path: Path) -> None:
    runner = CliRunner()
    sc = tmp_path / "sc.yaml"
    assert runner.invoke(cvsynth, ["new-scenario", "city-ev", "--out", str(sc)]).exit_code == 0
    data = tmp_path / "data"
    res = runner.invoke(
        cvsynth, ["generate", str(sc), "--out", str(data), "--vehicles", "2", "--days", "1", "--log-vehicles", "1"]
    )
    assert res.exit_code == 0, res.output
    assert runner.invoke(cvsynth, ["validate", str(data)]).exit_code == 0
    ev = tmp_path / "ev.parquet"
    steps = [
        ["ingest", str(data / "can"), str(data / "dlt"), "--dbc", str(data / "demo.dbc"), "--out", str(ev)],
        ["summary", str(ev)],
        ["findings", str(ev), "-r", "demo-dbc"],
        ["clusters", str(ev)],
        ["diff", str(ev), str(ev)],
        ["report", str(ev), "--out", str(tmp_path / "r.html")],
    ]
    for step in steps:
        res = runner.invoke(cvlog, step)
        assert res.exit_code == 0, (step, res.output, res.exception)
