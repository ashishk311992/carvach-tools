# Release checklist (milestone M4)

Nothing on this list happens without Ashish's explicit yes. Tick each item in the release pull request.

## Legal and content

- [ ] Ashish approves going public.
- [ ] Copyright holder name confirmed in NOTICE and headers.
- [ ] Clean-room confirmation: no customer, OEM or prior CarVach code, signal names, DBC content or logs (`scripts/check_confidential.py` passes with the full term list; manual review of the whole tree and git history).
- [ ] No customer named anywhere, including commit messages, issues and PRs.
- [ ] All data in the repo is synthetic or public (DBC, fixtures, examples, screenshots).
- [ ] DEPENDENCIES.md matches `uv.lock`; no GPL or AGPL; LGPL only as unmodified dependencies.
- [ ] Code of conduct decided; CLA process in place.
- [ ] SECURITY.md contact route works (private vulnerability reporting enabled).

## Quality

- [ ] CI green on Linux and Windows, Python 3.11 to 3.13.
- [ ] Coverage at or above 80%.
- [ ] Integration test meets its targets.
- [ ] Offline test passes.
- [ ] Fresh-install test from built wheels in a clean virtual environment, following the README quick start word for word.
- [ ] Generated DLT files checked in a third-party DLT viewer.
- [ ] MF4 ingest tested with the `mf4` extra.
- [ ] Docs site builds with `--strict`; CLI reference is fresh.

## Release

- [ ] Version set (drop `.dev0`), CHANGELOG section dated.
- [ ] Package names checked on PyPI.
- [ ] Repository visibility, PyPI publishing and any announcement each approved separately by Ashish.
