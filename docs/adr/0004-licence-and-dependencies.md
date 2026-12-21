# 0004. Apache 2.0 and the dependency licence policy

* Status: Accepted
* Date: 2026-12-21

## Context

The suite is part of an open-core strategy: free tools build trust and adoption, and paid workbenches build on them. The licence must suit companies with strict legal review, give a patent grant, and allow commercial editions.

## Decision

* Apache License 2.0 for all code, with LICENSE and NOTICE at the root and in each package, and an SPDX header in every source file (checked in CI by `scripts/check_headers.py`).
* Dependencies should be MIT, BSD, ISC, PSF or Apache 2.0.
* LGPL is acceptable only as an unmodified, dynamically imported library dependency, and must be listed in DEPENDENCIES.md. Today that is python-can (through cantools), plus asammdf as an opt-in extra.
* Anything GPL, AGPL or with an unclear licence needs Ashish's approval first. For example, the secret scanner in CI is gitleaks (MIT), not an AGPL tool.

## Consequences

* Automotive companies can adopt the tools without copyleft concerns.
* Each dependency change must update DEPENDENCIES.md, which PR review checks.
