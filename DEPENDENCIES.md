# Dependencies and licences

Runtime dependencies of both packages, with the licence declared in each package's metadata (checked 2026-12-21 against the versions in `uv.lock`). Update this file whenever a dependency changes.

## Direct runtime dependencies

| Package | Used by | Licence | Purpose |
|---|---|---|---|
| cantools | both | MIT | DBC parsing, CAN encode and decode |
| numpy | synthdata | BSD-3-Clause (plus bundled permissive parts) | numerics |
| polars | both | MIT | data frames |
| pyarrow | both | Apache-2.0 | Parquet read and write, file metadata |
| PyYAML | both | MIT | scenario and rule files |
| typer | both | MIT | command-line interface |
| rich | log-analyser | MIT | terminal tables |

## Transitive runtime dependencies

| Package | Pulled in by | Licence | Note |
|---|---|---|---|
| **python-can** | cantools | **LGPL-3.0-only** | Used unmodified as a library (allowed by policy: LGPL as an unmodified dependency). The analyser calls its log readers for BLF, TRC and MF4. Not vendored or modified. |
| bitstruct | cantools | MIT | |
| textparser | cantools | MIT | |
| argparse_addons | cantools | MIT | |
| crccheck | cantools | MIT | |
| wrapt | python-can | BSD-2-Clause | |
| packaging | python-can | Apache-2.0 OR BSD-2-Clause | |
| typing_extensions | python-can | PSF-2.0 | |
| polars-runtime-32 | polars | MIT | |
| pydantic, pydantic-core, annotated-types, typing-inspection | typer | MIT | |
| shellingham | typer | ISC | |
| annotated-doc | typer | MIT | |
| markdown-it-py, mdurl | rich | MIT | |
| pygments | rich | BSD-2-Clause | |
| colorama | typer (Windows) | BSD-3-Clause | |

## Rust readers (`rust/cvlog-core`, optional, not published yet)

Built only by developers and the `Rust core` CI job; `cvlog` works without it. Checked 2026-12-22 against `rust/cvlog-core/Cargo.lock` with `cargo metadata`: all 91 crates in the build are under permissive licences.

| Crate | Licence | Purpose |
|---|---|---|
| pyo3 | MIT OR Apache-2.0 | Python extension module |
| pyo3-arrow | MIT OR Apache-2.0 | hand Arrow tables to Python without copying |
| arrow-array, arrow-buffer, arrow-schema | Apache-2.0 | Arrow columns |
| flate2 (with zlib-rs) | MIT OR Apache-2.0 (zlib-rs: Zlib) | read `.gz` logs |
| memchr | Unlicense OR MIT | fast line splitting |

Transitive crates: 60 are `MIT OR Apache-2.0`; the rest are MIT, Apache-2.0, BSD-2-Clause, Zlib, CC0-1.0 (tiny-keccak), `Apache-2.0 WITH LLVM-exception`, or a choice that includes MIT or Apache-2.0. One crate offers `MIT OR Apache-2.0 OR LGPL-2.1-or-later`; we use it under MIT.

## Optional extras

| Extra | Package | Licence | Note |
|---|---|---|---|
| `carvach-log-analyser[mf4]` | asammdf | LGPL-3.0 | Needed by python-can to read MF4. Opt-in only, used unmodified. Not installed by default. |

## Development-only tools (not distributed)

pytest, pytest-cov, coverage (MIT / Apache-2.0), ruff (MIT), mypy (MIT), types-PyYAML (Apache-2.0), mkdocs-material (MIT), hatchling (MIT), gitleaks in CI (MIT).

## Policy

Prefer MIT, BSD and Apache-2.0. Ask Ashish before adding anything GPL, AGPL or with an unclear licence. LGPL is acceptable only as an unmodified library dependency and must be listed above.
