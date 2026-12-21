# Roadmap

This roadmap follows the CarVach open-source automotive tools plan. Quarters are a starting point for discussion, not a commitment. Each **gate** is a check before moving on: if outside engineers don't pick up the first tools, fix that before building the next layer.

Status key: ✅ done · 🟡 in progress · ⬜ not started

## Q1 2027: first two open-source tools (this repository)

The Log Analyser CLI and the Synthetic Vehicle Data generator, both Apache 2.0, both fully offline.

| Milestone | Scope | Status |
|---|---|---|
| **M0 Setup** | Repository scaffold, licence and NOTICE, CLAUDE.md, docs skeleton, CI, issue and PR templates | 🟡 built in the first session, awaiting review and merge |
| **M1 Synthetic data v0.1** | Scenarios and seeds, 4W/3W/2W presets, Indian driving patterns, physics consistency checks, six labelled fault types, Parquet, CSV, VSS JSON, candump and ASC CAN logs with the demo DBC, DLT logs | 🟡 first version built, awaiting review |
| **M2 Analyser ingest and summary** | DLT, candump, ASC, BLF, TRC, MF4 and text inputs; DBC decoding; one event table; `summary` | 🟡 first version built (MF4 untested), awaiting review |
| **M3 Analyser clusters, diff and report** | Findings and rules, template-mined failure clusters, run diff, self-contained HTML report | 🟡 first version built, awaiting review |
| **M4 Release candidate** | Docs complete, examples run end to end, release checklist signed off by Ashish before anything goes public | ⬜ |

Next steps inside Q1 are tracked in [docs/STATUS.md](docs/STATUS.md).

**Gate 1 (end of Q1):** are outside engineers installing, starring and filing issues on the two tools? If not, improve them (docs, formats, demo data) before starting the workbench.

## Q2 to Q3 2027: Testing Workbench, community edition

A free, single-user Testing and Validation Workbench built on the two tools above plus Test Bench Log Automation: run history, failure clusters and reports for one engineer.

* **Eclipse SDV and CARLA bundle.** Package the open stack as one tested install inside the community edition: Eclipse openDuT (distributed test benches), Eclipse Kuksa, Velocitas and COVESA VSS (vehicle signals), CARLA and esmini (scenarios and simulation). The aim is a working test and simulation setup in a day instead of months of integration.
* **Upstream contributions start now.** Fixes, connectors and documentation in openDuT, Kuksa and CARLA, so CarVach earns standing in those communities.
* Log analyser becomes the workbench's triage engine; synthetic data preloads trials so screens are useful from the first minute.

**Gate 2:** does the community edition have single users who come back? Only then build the team edition and its 1-month trial (paid, outside this repository).

## Q4 2027: VSS Mapper

Open-source converter between DBC/ARXML signals and COVESA VSS names. It is the starting point for the Design Workbench.

## 2028: Design Workbench

Start from the signal catalogue, building on the VSS Mapper, once Testing Workbench users have shown which signal problems hurt most. Communication matrix editor, variant tracking, requirements-to-signals links and the reality check against field data follow.

## Later goals

* A hosted Eclipse SDV and CARLA platform, only after the first tools and the workbench have users.
* Other open-source toolkit candidates from the plan, not yet scheduled: CAN Studio, Diagnostics Explorer, Test Report Builder, Calibration Diff, Battery Data Kit.

## Not in this repository

Paid layers stay closed and live elsewhere: team and enterprise workbench features, bench-to-field matching, the Vehicle Ledger, CarVach models, usage reporting and anything trained on customer data.
