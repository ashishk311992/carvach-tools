# Copyright 2026 CarVach
# SPDX-License-Identifier: Apache-2.0
"""``cvlog`` command-line interface."""

from __future__ import annotations

import datetime as dt
import json
from enum import StrEnum
from pathlib import Path
from typing import Annotated, Any

import polars as pl
import typer
from rich.console import Console
from rich.table import Table

from carvach_log_analyser import __version__

app = typer.Typer(
    name="cvlog",
    help="Analyse automotive head-unit and ECU logs (DLT, CAN, text) in bulk, fully offline.",
    no_args_is_help=True,
    add_completion=False,
)
console = Console()

EventsArg = Annotated[Path, typer.Argument(exists=True, dir_okay=False, help="Event table from 'cvlog ingest'.")]
RulesOpt = Annotated[
    list[str] | None,
    typer.Option("--rules", "-r", help="Extra rule file, or a packaged rule set name (e.g. demo-dbc). Repeatable."),
]
NoBuiltinOpt = Annotated[bool, typer.Option("--no-builtin", help="Do not load the built-in rules.")]


class Severity(StrEnum):
    INFO = "info"
    WARNING = "warning"
    ERROR = "error"
    CRITICAL = "critical"


MinSeverityOpt = Annotated[
    Severity | None, typer.Option("--min-severity", help="Only include findings at this severity or higher.")
]


def _filter_severity(found: pl.DataFrame, minimum: Severity | None) -> pl.DataFrame:
    from carvach_log_analyser.detect import SEVERITY_ORDER

    if minimum is None:
        return found
    allowed = [severity for severity, rank in SEVERITY_ORDER.items() if rank >= SEVERITY_ORDER[minimum.value]]
    return found.filter(pl.col("severity").is_in(allowed))


def _version(value: bool) -> None:
    if value:
        typer.echo(f"cvlog {__version__}")
        raise typer.Exit()


@app.callback()
def main(
    version: Annotated[
        bool, typer.Option("--version", callback=_version, is_eager=True, help="Show the version and exit.")
    ] = False,
) -> None:
    """CarVach Log Analyser. Makes no network calls and sends no usage data."""


def _jsonable(value: Any) -> Any:
    if isinstance(value, dt.datetime):
        return value.isoformat()
    return value


def _df_json(df: pl.DataFrame) -> list[dict[str, Any]]:
    return [{k: _jsonable(v) for k, v in row.items()} for row in df.iter_rows(named=True)]


def _print_table(df: pl.DataFrame, title: str | None = None, max_width: int = 80) -> None:
    table = Table(title=title, show_lines=False, header_style="bold")
    for col in df.columns:
        table.add_column(col, overflow="fold", max_width=max_width)
    for row in df.iter_rows():
        table.add_row(
            *[
                "" if v is None else (v.strftime("%Y-%m-%d %H:%M:%S") if isinstance(v, dt.datetime) else str(v))
                for v in row
            ]
        )
    console.print(table)


def _load(path: Path) -> tuple[pl.DataFrame, dict[str, Any]]:
    from carvach_log_analyser.schema import read_events

    try:
        return read_events(path)
    except Exception as exc:
        typer.secho(f"Cannot read {path}: {exc}", fg=typer.colors.RED, err=True)
        raise typer.Exit(2) from exc


def _rules(rules: list[str] | None, no_builtin: bool) -> list[Any]:
    from carvach_log_analyser.detect import RuleError, load_rules

    try:
        loaded = [] if no_builtin else load_rules("builtin")
        for r in rules or []:
            loaded += load_rules(r)
    except (RuleError, OSError) as exc:
        typer.secho(f"Rule error: {exc}", fg=typer.colors.RED, err=True)
        raise typer.Exit(2) from exc
    return loaded


@app.command()
def ingest(
    paths: Annotated[list[Path], typer.Argument(exists=True, help="Log files or folders (searched recursively).")],
    out: Annotated[Path, typer.Option("--out", "-o", help="Event table to write (Parquet).")] = Path("events.parquet"),
    dbc: Annotated[list[Path] | None, typer.Option(exists=True, dir_okay=False, help="DBC file. Repeatable.")] = None,
    year: Annotated[int | None, typer.Option(help="Year for text formats without one (default: file date).")] = None,
    tz_offset: Annotated[
        float, typer.Option(help="Hours to subtract from local-time logs (text, ASC) to get UTC, e.g. 5.5.")
    ] = 0.0,
) -> None:
    """Read DLT, CAN (candump, ASC, BLF, TRC, MF4) and text logs into one event table."""
    from carvach_log_analyser.ingest import ingest as run_ingest
    from carvach_log_analyser.schema import write_events

    result = run_ingest(paths, [str(p) for p in dbc or []], year=year, tz_offset_hours=tz_offset)
    write_events(result.events, out, result.meta)
    kinds: dict[str, int] = {}
    for f in result.files:
        kinds[f.kind] = kinds.get(f.kind, 0) + 1
    typer.echo(
        f"Ingested {result.events.height:,} events from {len(result.files)} files "
        f"({', '.join(f'{v} {k}' for k, v in sorted(kinds.items()))}) into {out}"
    )
    for f in result.files:
        if f.error:
            typer.secho(f"  skipped {f.path}: {f.error}", fg=typer.colors.YELLOW, err=True)
    if not result.files:
        typer.secho("No supported log files found.", fg=typer.colors.YELLOW, err=True)


@app.command()
def summary(
    events: EventsArg,
    as_json: Annotated[bool, typer.Option("--json", help="Print JSON.")] = False,
    window: Annotated[str, typer.Option(help="Time window for counts, e.g. 15m, 1h, 1d.")] = "1h",
) -> None:
    """Counts by file, level, ECU/app and time window; first and last error per file."""
    from carvach_log_analyser.summary import summarise, summary_to_json

    df, _ = _load(events)
    s = summarise(df, window=window)
    if as_json:
        typer.echo(json.dumps(summary_to_json(s), indent=2, default=str))
        return
    console.print(f"[bold]{s['events']:,} events[/] in {s['files']} files, {s['start']} to {s['end']}")
    console.print("By type: " + ", ".join(f"{k} {v:,}" for k, v in s["by_type"].items()))
    console.print("By level: " + ", ".join(f"{k} {v:,}" for k, v in s["by_level"].items()))
    _print_table(
        s["by_file"].select(
            "source_file", "type", "events", "errors", "warnings", "first_error_ts", "first_error", "last_error_ts"
        ),
        "Files",
        max_width=50,
    )
    if s["by_app"].height:
        _print_table(s["by_app"].head(15), "Top ECUs and apps")
    if s["windows"].height:
        _print_table(
            s["windows"].filter((pl.col("errors") > 0) | (pl.col("warnings") > 0)),
            f"Windows with warnings or errors ({window})",
        )


@app.command()
def findings(
    events: EventsArg,
    rules: RulesOpt = None,
    no_builtin: NoBuiltinOpt = False,
    out: Annotated[Path | None, typer.Option("--out", "-o", help="Write findings (.parquet, .csv or .json).")] = None,
    as_json: Annotated[bool, typer.Option("--json", help="Print JSON instead of a table.")] = False,
    detail: Annotated[bool, typer.Option("--all", help="List every finding, not the grouped view.")] = False,
    gap_factor: Annotated[float, typer.Option(help="CAN gap threshold, in multiples of the message period.")] = 3.0,
    min_severity: MinSeverityOpt = None,
) -> None:
    """Flag issues: error lines, crashes, CAN gaps, out-of-range signals and rule hits."""
    from carvach_log_analyser.detect import find_issues, summarise_findings

    df, meta = _load(events)
    found = _filter_severity(find_issues(df, meta, _rules(rules, no_builtin), gap_factor=gap_factor), min_severity)
    if out is not None:
        suffix = out.suffix.lower()
        if suffix == ".csv":
            found.write_csv(out)
        elif suffix == ".json":
            out.write_text(json.dumps(_df_json(found), indent=2), encoding="utf-8")
        else:
            found.write_parquet(out)
        typer.echo(f"Wrote {found.height:,} findings to {out}")
    if as_json:
        typer.echo(json.dumps(_df_json(found if detail else summarise_findings(found)), indent=2))
    elif out is None or detail:
        if detail:
            _print_table(found.select("ts", "severity", "title", "detail", "source_file", "record"), "Findings")
        else:
            _print_table(summarise_findings(found), f"{found.height:,} findings")


@app.command()
def clusters(
    events: EventsArg,
    top: Annotated[int, typer.Option(help="How many clusters to show.")] = 20,
    min_level: Annotated[str, typer.Option(help="Lowest level to cluster: debug, info, warn, error.")] = "warn",
    sort: Annotated[str, typer.Option(help="Rank by spread (files), size (lines) or score.")] = "spread",
    similarity: Annotated[float, typer.Option(help="Template similarity threshold, 0-1.")] = 0.5,
    as_json: Annotated[bool, typer.Option("--json", help="Print JSON.")] = False,
) -> None:
    """Group warning and error lines into templates and rank them by spread and size."""
    from carvach_log_analyser.cluster import assign_clusters, rank_clusters

    df, _ = _load(events)
    ranked = rank_clusters(assign_clusters(df, min_level=min_level, sim_threshold=similarity), sort=sort).head(top)
    if as_json:
        typer.echo(json.dumps(_df_json(ranked), indent=2))
        return
    _print_table(
        ranked.select("cluster", "template", "count", "files", "worst_level", "first", "example"),
        f"Top {ranked.height} failure clusters",
        max_width=70,
    )


@app.command()
def diff(
    run_a: Annotated[Path, typer.Argument(exists=True, dir_okay=False, help="Baseline event table.")],
    run_b: Annotated[Path, typer.Argument(exists=True, dir_okay=False, help="Event table to compare.")],
    as_json: Annotated[bool, typer.Option("--json", help="Print JSON.")] = False,
    show_same: Annotated[bool, typer.Option(help="Also list unchanged items.")] = False,
    factor: Annotated[float, typer.Option(help="Rate change (per log hour) that counts as more/fewer.")] = 2.0,
) -> None:
    """Compare two runs or builds: new, missing and changed error clusters, findings and CAN timing."""
    from carvach_log_analyser.diff import diff_runs

    a, meta_a = _load(run_a)
    b, meta_b = _load(run_b)
    result = diff_runs(a, b, meta_a, meta_b, factor=factor)
    if as_json:
        typer.echo(json.dumps(result.to_json(), indent=2, default=str))
        return
    keep = pl.lit(True) if show_same else pl.col("status") != "same"
    _print_table(result.clusters.filter(keep).select("status", "template", "count_a", "count_b"), "Error clusters")
    _print_table(result.findings.filter(keep), "Findings")
    if result.timing.height:
        _print_table(result.timing.filter(keep).with_columns(pl.col(pl.Float64).round(1)), "CAN message periods")


@app.command()
def report(
    events: EventsArg,
    out: Annotated[Path, typer.Option("--out", "-o", help="HTML file to write.")] = Path("report.html"),
    rules: RulesOpt = None,
    no_builtin: NoBuiltinOpt = False,
    title: Annotated[str, typer.Option(help="Report title.")] = "Log analysis report",
    top: Annotated[int, typer.Option(help="Clusters to include.")] = 30,
    min_severity: MinSeverityOpt = None,
) -> None:
    """Write one self-contained HTML report: summary, findings, timeline, clusters, files."""
    from carvach_log_analyser.detect import find_issues
    from carvach_log_analyser.report import build_report

    df, meta = _load(events)
    found = _filter_severity(find_issues(df, meta, _rules(rules, no_builtin)), min_severity)
    build_report(df, meta, found, out, title=title, top_clusters=top)
    typer.echo(f"Wrote {out} ({found.height:,} findings)")


@app.command("rules")
def list_rules() -> None:
    """List packaged rule sets and their rules."""
    from carvach_log_analyser.detect import load_rules, packaged_rule_sets

    for name in packaged_rule_sets():
        typer.echo(f"{name}:")
        for r in load_rules(name):
            typer.echo(f"  {r.id:22s} {r.type:17s} {r.severity:9s} {r.title}")


if __name__ == "__main__":  # pragma: no cover
    app()
