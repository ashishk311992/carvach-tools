# Copyright 2026 CarVach
# SPDX-License-Identifier: Apache-2.0
from __future__ import annotations

import json
import re
from pathlib import Path

import click
import polars as pl
import pytest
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


@pytest.fixture
def severity_events(tmp_path: Path) -> tuple[Path, Path]:
    log = tmp_path / "synthetic.log"
    log.write_text(
        "2026-01-01T00:00:01Z INFO [test] synthetic notice\n"
        "2026-01-01T00:00:02Z WARN [test] Rx timeout\n"
        "2026-01-01T00:00:03Z ERROR [test] watchdog\n"
        "2026-01-01T00:00:04Z FATAL [test] process exited on signal 11\n",
        encoding="utf-8",
    )
    rules = tmp_path / "rules.yaml"
    rules.write_text(
        "rules: [{id: notice, type: log_pattern, pattern: 'synthetic notice', severity: info, title: Notice}]",
        encoding="utf-8",
    )
    events = tmp_path / "events.parquet"
    result = runner.invoke(app, ["ingest", str(log), "--out", str(events)])
    assert result.exit_code == 0, result.output
    return events, rules


@pytest.mark.parametrize(
    ("minimum", "expected"),
    [
        (None, {"info", "warning", "error", "critical"}),
        ("info", {"info", "warning", "error", "critical"}),
        ("warning", {"warning", "error", "critical"}),
        ("error", {"error", "critical"}),
        ("critical", {"critical"}),
    ],
)
def test_findings_min_severity(severity_events: tuple[Path, Path], minimum: str | None, expected: set[str]) -> None:
    events, rules = severity_events
    args = ["findings", str(events), "--rules", str(rules)]
    if minimum is not None:
        args += ["--min-severity", minimum]
    grouped = runner.invoke(app, [*args, "--json"])
    assert grouped.exit_code == 0, grouped.output
    groups = json.loads(grouped.output)
    assert {row["severity"] for row in groups} == expected
    assert sum(row["findings"] for row in groups) == len(expected)

    detailed = runner.invoke(app, [*args, "--json", "--all"])
    assert detailed.exit_code == 0, detailed.output
    rows = json.loads(detailed.output)
    assert {row["severity"] for row in rows} == expected
    assert len(rows) == len(expected)

    table = runner.invoke(app, args)
    assert table.exit_code == 0, table.output
    assert f"{len(expected)} findings" in table.output


@pytest.mark.parametrize("suffix", [".csv", ".json", ".parquet"])
def test_findings_min_severity_exports(severity_events: tuple[Path, Path], tmp_path: Path, suffix: str) -> None:
    events, rules = severity_events
    out = tmp_path / f"filtered{suffix}"
    result = runner.invoke(
        app, ["findings", str(events), "--rules", str(rules), "--min-severity", "error", "--out", str(out)]
    )
    assert result.exit_code == 0, result.output
    assert "Wrote 2 findings" in result.output
    if suffix == ".json":
        rows = json.loads(out.read_text(encoding="utf-8"))
        assert {row["severity"] for row in rows} == {"error", "critical"}
    else:
        df = pl.read_csv(out) if suffix == ".csv" else pl.read_parquet(out)
        assert set(df["severity"]) == {"error", "critical"}
        assert df.height == 2


def test_report_min_severity(severity_events: tuple[Path, Path], tmp_path: Path) -> None:
    events, rules = severity_events
    out = tmp_path / "report.html"
    args = ["report", str(events), "--rules", str(rules), "--out", str(out)]
    baseline = runner.invoke(app, args)
    assert baseline.exit_code == 0, baseline.output
    assert "4 findings" in baseline.output
    result = runner.invoke(app, [*args, "--min-severity", "error"])
    assert result.exit_code == 0, result.output
    assert "2 findings" in result.output
    page = out.read_text(encoding="utf-8")
    assert '<div class="tile"><b>2</b>Findings</div>' in page
    assert '<div class="tile"><b>0</b>Warnings</div>' in page
    assert '<div class="tile"><b>1</b>Errors</div>' in page
    assert '<div class="tile"><b>1</b>Critical</div>' in page
    assert "All findings (2)" in page
    assert re.findall(r'class="sev"[^>]*>([^<]+)', page) == ["critical", "error", "error", "critical"]
    assert "warning: Timeout" not in page


@pytest.mark.parametrize("command", ["findings", "report"])
def test_min_severity_invalid(severity_events: tuple[Path, Path], command: str) -> None:
    events, _ = severity_events
    result = runner.invoke(app, [command, str(events), "--min-severity", "bogus"])
    assert result.exit_code == 2
    # Rich colours and boxes the error when it thinks it has a terminal (as on CI),
    # so compare the plain text with colour codes and box borders removed.
    text = re.sub(r"[\s│╭╮╰╯─]+", " ", click.unstyle(result.output))
    assert "min-severity" in text and "bogus" in text
    assert all(severity in text for severity in ("info", "warning", "error", "critical"))


def test_min_severity_empty(tmp_path: Path) -> None:
    log = tmp_path / "warning.log"
    log.write_text("2026-01-01T00:00:00Z WARN [test] Rx timeout\n", encoding="utf-8")
    events = tmp_path / "events.parquet"
    assert runner.invoke(app, ["ingest", str(log), "--out", str(events)]).exit_code == 0
    result = runner.invoke(app, ["findings", str(events), "--min-severity", "error", "--json"])
    assert result.exit_code == 0, result.output
    assert json.loads(result.output) == []
    out = tmp_path / "report.html"
    result = runner.invoke(app, ["report", str(events), "--min-severity", "error", "--out", str(out)])
    assert result.exit_code == 0, result.output
    assert "0 findings" in result.output
    assert "No findings." in out.read_text(encoding="utf-8")
