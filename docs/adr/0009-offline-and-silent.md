# 0009. Offline and silent

* Status: Accepted
* Date: 2026-12-21

## Context

Vehicle logs are often confidential and are analysed on air-gapped or tightly controlled machines. Trust in an open-source tool depends on it not phoning home.

## Decision

* Neither tool makes network calls: no update checks, telemetry, crash reporting, or downloads of fonts or scripts. The HTML report is self-contained (inline CSS and SVG).
* A test (`test_offline.py`) blocks sockets and runs the full generate, ingest, findings and report workflow.

## Consequences

* Features that need data (for example, DTC descriptions) ship it inside the package.
* Any future online feature must be opt-in and requires a new ADR.
