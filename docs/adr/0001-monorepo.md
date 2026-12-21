# 0001. One repository with two packages

* Status: Accepted (Ashish delegated the decision, 2026-12-21)
* Date: 2026-12-21

## Context

The build brief suggested a separate repository per tool. The two tools are closely linked in their first year: the generator is the analyser's test oracle, both read and write DLT and the demo DBC, and the integration tests run both. They also share CI, licence checks and docs.

## Decision

Keep one repository, `carvach-tools`, as a uv workspace with two independently installable packages:

* `packages/synthdata` publishes `carvach-synthdata` with the `cvsynth` command.
* `packages/log-analyser` publishes `carvach-log-analyser` with the `cvlog` command.

Neither package imports the other at runtime. The analyser's test suite depends on the generator, and that dependency is declared only in the development group.

## Consequences

* One pull request can change a format on both sides together with the test that proves they agree.
* One CI setup, one docs site, one set of policies.
* Releases share a version number. If the tools need separate release rhythms, they can be split later with `git filter-repo` while keeping history, because the package boundaries already exist.
* Users who want only one tool still install only that package.

## Alternatives considered

* **Two repositories, as in the brief.** Cleaner ownership and separate issue trackers, but cross-tool changes need two coordinated PRs and a pinned dev dependency. Worth revisiting when more tools are added (Gate 1 in the roadmap).
