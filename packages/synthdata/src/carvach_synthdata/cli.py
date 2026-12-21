# Copyright 2026 CarVach
# SPDX-License-Identifier: Apache-2.0
"""``cvsynth`` command-line interface."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Annotated

import typer

from carvach_synthdata import __version__
from carvach_synthdata.faults import FAULT_TYPES
from carvach_synthdata.scenario import ScenarioError, list_templates, load_scenario, template_text

app = typer.Typer(
    name="cvsynth",
    help="Generate reproducible, labelled synthetic EV fleet data (signals, CAN, DLT).",
    no_args_is_help=True,
    add_completion=False,
)


def _version(value: bool) -> None:
    if value:
        typer.echo(f"cvsynth {__version__}")
        raise typer.Exit()


@app.callback()
def main(
    version: Annotated[
        bool, typer.Option("--version", callback=_version, is_eager=True, help="Show the version and exit.")
    ] = False,
) -> None:
    """Synthetic Vehicle Data generator. All output is synthetic."""


@app.command("new-scenario")
def new_scenario(
    template: Annotated[str, typer.Argument(help="Template name; see 'cvsynth templates'.")],
    out: Annotated[Path, typer.Option("--out", "-o", help="Where to write the scenario YAML.")],
    force: Annotated[bool, typer.Option(help="Overwrite an existing file.")] = False,
) -> None:
    """Write a scenario YAML from a built-in template, ready to edit."""
    try:
        text = template_text(template)
    except ScenarioError as exc:
        raise typer.BadParameter(str(exc)) from exc
    if out.exists() and not force:
        raise typer.BadParameter(f"{out} exists; pass --force to overwrite")
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(text, encoding="utf-8")
    typer.echo(f"Wrote {out}")


@app.command()
def templates() -> None:
    """List built-in scenario templates."""
    for name in list_templates():
        typer.echo(name)


@app.command()
def faults() -> None:
    """List the fault types that can be injected."""
    for name, desc in FAULT_TYPES.items():
        typer.echo(f"{name:20s} {desc}")


@app.command()
def generate(
    scenario: Annotated[Path, typer.Argument(exists=True, dir_okay=False, help="Scenario YAML file.")],
    out: Annotated[Path, typer.Option("--out", "-o", help="Output folder.")],
    seed: Annotated[int, typer.Option(help="Random seed. Same scenario + seed = same output.")] = 0,
    vehicles: Annotated[int | None, typer.Option(help="Override fleet.vehicles.")] = None,
    days: Annotated[int | None, typer.Option(help="Override fleet.days.")] = None,
    formats: Annotated[
        str | None, typer.Option(help="Comma-separated subset of parquet,csv,vss,candump,asc,dlt.")
    ] = None,
    log_vehicles: Annotated[int | None, typer.Option(help="How many vehicles get CAN and DLT logs.")] = None,
) -> None:
    """Simulate a fleet and write signals, logs and ground-truth labels."""
    from carvach_synthdata.generate import generate as run_generate

    try:
        sc = load_scenario(scenario)
        if vehicles is not None:
            sc.vehicles = vehicles
        if days is not None:
            sc.days = days
        if formats is not None:
            sc.formats = tuple(f.strip() for f in formats.split(",") if f.strip())
        if log_vehicles is not None:
            sc.log_vehicles = log_vehicles
        sc.validate()
    except (ScenarioError, ValueError) as exc:
        typer.secho(f"Invalid scenario: {exc}", fg=typer.colors.RED, err=True)
        raise typer.Exit(2) from exc
    manifest = run_generate(sc, seed, out)
    c = manifest["counts"]
    typer.echo(
        f"Generated {c['signal_rows']} signal rows, {c['segments']} segments, "
        f"{c['faults']} faults ({c['fault_events']} fault events) in {out}"
    )


@app.command()
def validate(
    folder: Annotated[Path, typer.Argument(exists=True, file_okay=False, help="A cvsynth output folder.")],
    as_json: Annotated[bool, typer.Option("--json", help="Print results as JSON.")] = False,
) -> None:
    """Check a generated dataset: files intact, physics consistent, logs parse."""
    from carvach_synthdata.validate import validate_dataset

    checks = validate_dataset(folder)
    if as_json:
        typer.echo(json.dumps([c.__dict__ for c in checks], indent=2))
    else:
        for c in checks:
            mark = typer.style("PASS", fg=typer.colors.GREEN) if c.passed else typer.style("FAIL", fg=typer.colors.RED)
            typer.echo(f"{mark}  {c.name}: {c.detail}")
    if not all(c.passed for c in checks):
        raise typer.Exit(1)


if __name__ == "__main__":  # pragma: no cover
    app()
