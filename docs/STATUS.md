# Status and progress log

Newest entry first. Each session adds an entry: date, what was done, what is next, blockers, and open questions for Ashish.

## 2026-12-23: lab benchmarks behind the blog posts

* Added `bench/blog/`: `storage_layout.py`, `clickhouse_layout.py` and `decode_once.py`, a README, and the result files from the run quoted in the posts (2-core cloud VM, 23 December 2026). The posts' "Reproduce it" commands point at these paths on `main`.
* Synthetic data only (`cvsynth`, dataset scenario `fleet-4w-city`, seeds 2027 to 2031). No package code changed and no package dependency added. Running the scripts needs polars, pyarrow, numpy and chdb (Apache 2.0), installed by the reader with pip.
* Tested: all three scripts re-run from this branch with the commands in the README. Sizes, row counts and rows read match `results/`; times vary a little from run to run. Ruff, format and header checks pass.
* Next: Ashish to review and merge. Until then the commands in the published posts fail at the `python bench/blog/...` step.

## 2026-12-22: severity filtering (issue #9)

* Added `--min-severity` to `cvlog findings` and `cvlog report`, preserving the default and applying the existing severity order to all findings outputs. Added synthetic regression tests and updated CLI reference and usage docs.
* Next: maintainer review and CI. No new dependencies or changes to detection rules.

## 2026-12-21 (evening): repository public

* Ashish made the repository public. Before that, the tree and full git history were scanned for client and project names and VINs: none found. Private vulnerability reporting is on; description and topics are set.
* Hosted CI did not run under the earlier owners (both GitHub accounts were locked for billing). The repository now lives at `itsjungleee/carvach-tools`, the account for all CarVach open-source repositories.

## 2026-12-21 (evening): 0.1.0 published to PyPI

* `carvach-synthdata` 0.1.0 and `carvach-log-analyser` 0.1.0 are on PyPI (https://pypi.org/project/carvach-synthdata/, https://pypi.org/project/carvach-log-analyser/). Uploaded from Ashish's Mac with twine and an account-wide API token; the files are byte-identical to the builds tested on Linux and macOS. A clean `pip install` from PyPI runs the quick start.
* The repository moved to a second account (now at `itsjungleee/carvach-tools`). GitHub Actions does not start on that account either (`startup_failure` even for a one-line workflow); cause not yet known. Checks run with `scripts/ci_local.sh` on Linux and macOS pass; Windows is still untested.
* Next: revoke the account-wide PyPI token and create project-scoped tokens (or set up trusted publishing once Actions works); resolve Actions on the new account or add a self-hosted runner; then the earlier list below.

## 2026-12-21 (later): decisions applied, 0.1.0 release

### Decisions from Ashish

* Monorepo: Claude's call. Kept one repository with two packages; [ADR 0001](adr/0001-monorepo.md) accepted.
* Copyright: headers keep "CarVach"; NOTICE states that CarVach is a brand of Yaanpedia Technology Private Limited, the legal owner.
* Code of conduct: Contributor Covenant 2.1 adopted.
* CLA: Claude's call. Own short CLA modelled on the Apache ICLA/CCLA, collected with the CLA Assistant Lite action ([ADR 0010](adr/0010-contributor-licence-agreement.md)).
* PyPI: Ashish approved publishing. Version set to 0.1.0 (alpha) for both packages. Direct upload from the Claude session is not possible (its network proxy cannot carry a PyPI credential), so publishing goes through the trusted-publishing workflow `.github/workflows/publish.yml` ([Releasing](releasing.md)). Built and checked locally; not yet on PyPI.
* GitHub repository: Ashish asked Claude to set it up. This session cannot create repositories directly, so it is offered to Ashish to create (private) in the Claude app; the branch is pushed and a draft PR opened once it exists.

### CI on GitHub

GitHub refused to start the Actions jobs on PR #1 because of an account billing problem. The same checks pass when run with `scripts/ci_local.sh` in the Claude session (Linux, Python 3.11 to 3.13); Windows has not been run anywhere.

### Next

1. Push `claude/first-tools` to the new private repository, open the draft PR, confirm CI is green (first run of the Windows job).
2. Ashish: add the two PyPI pending publishers and the `pypi` GitHub environment ([Releasing](releasing.md)), merge the PR, run **Publish to PyPI** with version 0.1.0.
3. Add the `CARVACH_BLOCKED_TERMS` secret and enable private vulnerability reporting.
4. Have a lawyer review CLA.md before the first outside pull request.
5. Set up the contact address on carvach.com that CODE_OF_CONDUCT.md and SECURITY.md point to (for example a conduct@ and security@ alias).
6. Remaining M3/M4 checks: MF4 ingest, generated DLT files in a third-party viewer, 50-vehicle performance run.

## 2026-12-21: first build (milestones M0 to M2, most of M3)

### Done

* Repository scaffold as a uv workspace with two packages, Apache 2.0 LICENSE and NOTICE, licence headers, Ruff, mypy, pytest with coverage, MkDocs site, CI workflow, issue and PR templates.
* **`cvsynth` 0.1.0.dev0**: scenarios and three templates, EV physics, six labelled fault types, Parquet, CSV, VSS JSON, candump, ASC and DLT output, manifest with hashes, `validate`.
* **`cvlog` 0.1.0.dev0**: ingest for DLT, candump, ASC, BLF, TRC, MF4 and text logs with DBC decoding; `summary`, `findings` with YAML rules, `clusters`, `diff`, HTML `report`.
* Integration test scoring `cvlog` findings against `cvsynth` labels: at least 95% recall per episode kind, no false CAN gaps, quiet on a healthy fleet.
* Offline test: the whole workflow runs with sockets blocked.
* Documentation: README, ARCHITECTURE, ROADMAP, CLAUDE.md, CONTRIBUTING, CHANGELOG, SECURITY, CODE_OF_CONDUCT, DEPENDENCIES, nine ADRs, user guide and generated CLI reference.
* Checks at the end of the session: see the PR description (tests, coverage, lint, types, headers, docs build).

### Next

1. Ashish reviews the draft PR and the open questions below.
2. Create the private GitHub repository under the confirmed account or organisation, push the branch, and confirm CI is green on GitHub (including the Windows job, not yet run).
3. M3 polish: test MF4 input with the `mf4` extra; check generated DLT files in a third-party DLT viewer; a larger performance test (50 vehicles, 7 days).
4. M4: work through [the release checklist](release-checklist.md).

### Blockers

* **No GitHub remote yet.** The account or organisation is not confirmed and this session's GitHub token did not authenticate, so the work is committed on a local branch only and no PR could be opened.

### Open questions for Ashish (answered in the entry above)

1. **Monorepo or two repositories?** The brief said two; this build uses one repository with two packages ([ADR 0001](adr/0001-monorepo.md), status Proposed).
2. **GitHub account or organisation** for the private repository.
3. **Copyright holder name** in the headers and NOTICE: currently "CarVach". Should it be the full legal entity name?
4. **Code of conduct**: keep the short original text, or adopt the Contributor Covenant before going public?
5. **CLA**: which contributor licence agreement (and tool) to use before accepting outside contributions?
6. **Package names on PyPI**: `carvach-synthdata` and `carvach-log-analyser` (not registered; nothing will be published without your yes).
