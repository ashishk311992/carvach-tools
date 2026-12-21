# Release checklist (milestone M4)

Nothing on this list happens without Ashish's explicit yes. Tick each item in the release pull request.

## Legal and content

- [x] Ashish approves publishing the packages (0.1.0, 2026-12-21). Making the repository public is a separate yes.
- [x] Copyright holder name confirmed in NOTICE and headers.
- [ ] Clean-room confirmation: no customer, OEM or prior CarVach code, signal names, DBC content or logs (`scripts/check_confidential.py` passes with the full term list; manual review of the whole tree and git history).
- [ ] No customer named anywhere, including commit messages, issues and PRs.
- [ ] All data in the repo is synthetic or public (DBC, fixtures, examples, screenshots).
- [ ] DEPENDENCIES.md matches `uv.lock`; no GPL or AGPL; LGPL only as unmodified dependencies.
- [x] Code of conduct decided (Contributor Covenant 2.1); CLA process in place (needs legal review).
- [ ] SECURITY.md contact route works (private vulnerability reporting enabled).

## Quality

- [ ] CI green on Linux and Windows, Python 3.11 to 3.13.
- [ ] Coverage at or above 80%.
- [ ] Integration test meets its targets.
- [ ] Offline test passes.
- [x] Fresh-install test from built wheels in a clean virtual environment (Python 3.12, Linux).
- [ ] Generated DLT files checked in a third-party DLT viewer.
- [ ] MF4 ingest tested with the `mf4` extra.
- [ ] Docs site builds with `--strict`; CLI reference is fresh.

## Release

- [x] Version set (0.1.0), CHANGELOG section dated.
- [x] Package names checked on PyPI (both free on 2026-12-21).
- [x] PyPI publishing approved by Ashish; 0.1.0 published 2026-12-21.
- [ ] Repository visibility and any announcement each approved separately by Ashish.
