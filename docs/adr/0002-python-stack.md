# 0002. Python 3.11, Typer, Polars and PyArrow

* Status: Accepted
* Date: 2026-12-21

## Context

The target users are automotive validation, diagnostics and data engineers. Most of them already use Python for scripting and analysis. The tools must handle millions of log rows on a laptop and install with `pip`.

## Decision

* Python 3.11 or newer, packaged with `pyproject.toml` and hatchling, managed with uv.
* Typer for the command-line interfaces, which also lets the CLI reference be generated from code.
* Polars for data frames and PyArrow for Parquet and its metadata. NumPy for the simulation.
* cantools for DBC parsing. python-can for binary CAN log formats.
* pytest with an 80% coverage gate, Ruff for linting and formatting, mypy for types, MkDocs Material for docs.

## Consequences

* Fast columnar processing without a database, and Parquet outputs readable from pandas, DuckDB, Spark and others.
* Polars has a smaller user base than pandas. Outputs are plain Parquet, so users are not tied to it.
* Hot paths (DLT parsing, CAN decoding) are pure Python plus NumPy. Rust could replace them later behind the same interfaces if speed becomes an issue.

## Alternatives considered

* **pandas**: slower and heavier on memory for millions of rows.
* **Rust or Go**: faster single binaries, but harder for the target audience to extend with rules and scripts.
* **Click or argparse**: Typer sits on Click and gives typed signatures with less code.
