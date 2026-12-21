# Copyright 2026 CarVach
# SPDX-License-Identifier: Apache-2.0
from __future__ import annotations

import json
import re
from pathlib import Path

import polars as pl
from typer.testing import CliRunner

from carvach_log_analyser import __version__
from carvach_log_analyser.cli import app
from carvach_log_analyser.diff import diff_runs
from carvach_log_analyser.schema import read_events

runner = CliRunner()


def test_diff_finds_new_failures(healthy_events: Path, faulty_events: Path) -> None:
    a, ma = read_events(healthy_events)
    b, mb = read_events(faulty_events)
    res = diff_runs(a, b, ma, mb)
    new = res.clusters.filter(pl.col("status") == "new")["template"].to_list()
    assert any("exited on signal" in t for t in new)
    assert any("Rx timeout" in t for t in new)
    assert res.findings.filter(pl.col("status") == "new").height > 0
    assert set(res.timing["status"]) <= {"same", "changed", "new", "missing"}
    assert res.timing.height == 7  # the seven cyclic demo messages
    assert 0x601 not in res.timing["can_id"].to_list()  # event-only DTC message has no period
    reverse = diff_runs(b, a, mb, ma)
    assert "missing" in set(reverse.clusters["status"])
    assert json.dumps(res.to_json(), default=str)


def test_report_is_self_contained(faulty_events: Path, tmp_path: Path) -> None:
    out = tmp_path / "r.html"
    res = runner.invoke(app, ["report", str(faulty_events), "--out", str(out), "-r", "demo-dbc"])
    assert res.exit_code == 0, res.output
    page = out.read_text()
    for section in ("Findings", "Timeline", "Failure clusters", "Files", "<svg"):
        assert section in page
    assert not re.search(r"""(src|href)=["']https?://""", page)
    assert "<script" not in page


def test_cli_end_to_end(faulty_run: Path, tmp_path: Path) -> None:
    ev = tmp_path / "ev.parquet"
    res = runner.invoke(
        app,
        [
            "ingest",
            str(faulty_run / "can"),
            str(faulty_run / "dlt"),
            "--dbc",
            str(faulty_run / "demo.dbc"),
            "--out",
            str(ev),
        ],
    )
    assert res.exit_code == 0, res.output
    assert "candump" in res.output and ev.exists()
    assert runner.invoke(app, ["summary", str(ev)]).exit_code == 0
    js = json.loads(runner.invoke(app, ["summary", str(ev), "--json"]).output)
    assert js["events"] > 0 and js["by_type"]["can"] > 0
    res = runner.invoke(app, ["findings", str(ev), "-r", "demo-dbc", "--json"])
    assert res.exit_code == 0 and json.loads(res.output)
    for suffix in (".csv", ".json", ".parquet"):
        res = runner.invoke(app, ["findings", str(ev), "--out", str(tmp_path / f"f{suffix}")])
        assert res.exit_code == 0 and (tmp_path / f"f{suffix}").exists()
    assert runner.invoke(app, ["findings", str(ev), "--all"]).exit_code == 0
    res = runner.invoke(app, ["clusters", str(ev), "--json", "--top", "5"])
    assert res.exit_code == 0 and len(json.loads(res.output)) <= 5
    assert runner.invoke(app, ["clusters", str(ev)]).exit_code == 0
    assert runner.invoke(app, ["diff", str(ev), str(ev)]).exit_code == 0
    assert runner.invoke(app, ["diff", str(ev), str(ev), "--json", "--show-same"]).exit_code == 0
    assert "demo-dbc" in runner.invoke(app, ["rules"]).output
    assert __version__ in runner.invoke(app, ["--version"]).output


def test_cli_errors(tmp_path: Path) -> None:
    bad = tmp_path / "bad.parquet"
    pl.DataFrame({"a": [1]}).write_parquet(bad)
    assert runner.invoke(app, ["summary", str(bad)]).exit_code == 2
    rules = tmp_path / "r.yaml"
    rules.write_text("rules: [{id: x, type: nope, title: t}]")
    (tmp_path / "logs").mkdir()
    (tmp_path / "logs" / "a.log").write_text("2027-01-04T08:00:00Z ERROR [x] boom\n")
    ev = tmp_path / "ev.parquet"
    assert runner.invoke(app, ["ingest", str(tmp_path / "logs"), "--out", str(ev)]).exit_code == 0
    assert runner.invoke(app, ["findings", str(ev), "-r", str(rules)]).exit_code == 2
    res = runner.invoke(app, ["ingest", str(tmp_path / "logs" / "a.log"), "--out", str(tmp_path / "e2.parquet")])
    assert res.exit_code == 0
