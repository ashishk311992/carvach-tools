# 0003. Clean-room implementation and synthetic data only

* Status: Accepted
* Date: 2026-12-21

## Context

CarVach has done log analysis work for automotive customers, including a leading OEM. The public tools must carry no customer code, signal names, DBC content, logs or know-how covered by agreements, and must be safe to publish.

## Decision

* Write both tools from scratch from public specifications (AUTOSAR DLT protocol, DBC as read by cantools, candump and ASC text formats) and general engineering knowledge. Do not open or copy from any CarVach, customer or OEM repository.
* The demo DBC (`demo.dbc`), its signal names and all ECU and app identifiers are invented. Message IDs and names are generic.
* All test data and examples are produced by `cvsynth` or written by hand in tests. No real log, trace or DBC is committed, attached to an issue or used in CI.
* Only real standards are referenced by name, such as SAE J2012 for the DTC code format and one public generic code (P0562, system voltage low).
* A CI job scans for a confidential term list kept as a repository secret, so the list itself is never committed.

## Consequences

* Rules and detectors are generic. Customer-specific checks live in private rule files that users load with `--rules`.
* Realism depends on the simulation models rather than on real recordings, so the models are documented and their limits stated.
