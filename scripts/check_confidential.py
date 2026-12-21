# Copyright 2026 CarVach
# SPDX-License-Identifier: Apache-2.0
"""Fail if any tracked file mentions a confidential term.

The terms (customer names, internal project names, real signal or ECU names)
are never stored in this repository. CI reads them from the
CARVACH_BLOCKED_TERMS secret: one term per line, or separated by '|'.
Locally, export the variable before running. Without it, the check is skipped.
"""

from __future__ import annotations

import os
import re
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def main() -> int:
    raw = os.environ.get("CARVACH_BLOCKED_TERMS", "")
    terms = [t.strip() for t in re.split(r"[\n|]", raw) if t.strip()]
    if not terms:
        print("CARVACH_BLOCKED_TERMS not set; confidential-term check skipped")
        return 0
    pattern = re.compile("|".join(re.escape(t) for t in terms), re.IGNORECASE)
    files = subprocess.run(["git", "ls-files"], cwd=ROOT, capture_output=True, text=True, check=True).stdout
    hits = 0
    for rel in files.splitlines():
        path = ROOT / rel
        try:
            text = path.read_text(encoding="utf-8")
        except (UnicodeDecodeError, OSError):
            text = path.read_bytes().decode("latin-1")
        for lineno, line in enumerate(text.splitlines(), 1):
            if pattern.search(line):
                # Never print the matched term itself: CI logs may be visible to others.
                print(f"{rel}:{lineno}: contains a blocked term")
                hits += 1
    if hits:
        print(f"{hits} line(s) contain blocked terms. Remove them before merging.")
        return 1
    print(f"Confidential-term check passed ({len(terms)} terms)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
