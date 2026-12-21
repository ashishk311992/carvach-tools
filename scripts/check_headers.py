# Copyright 2026 CarVach
# SPDX-License-Identifier: Apache-2.0
"""Check that every Python source file carries the licence header and that the
LICENSE and NOTICE copies inside each package match the repository root.

Usage: python scripts/check_headers.py [--fix]
"""

from __future__ import annotations

import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
HEADER = "# Copyright 2026 CarVach\n# SPDX-License-Identifier: Apache-2.0\n"
SPDX = "SPDX-License-Identifier: Apache-2.0"


def tracked_python_files() -> list[Path]:
    try:
        out = subprocess.run(["git", "ls-files", "*.py"], cwd=ROOT, capture_output=True, text=True, check=True)
        files = [ROOT / line for line in out.stdout.splitlines() if line]
    except (OSError, subprocess.CalledProcessError):
        files = []
    if not files:
        files = [p for p in ROOT.rglob("*.py") if ".venv" not in p.parts and "site" not in p.parts]
    return sorted(files)


def main() -> int:
    fix = "--fix" in sys.argv
    bad: list[str] = []
    for path in tracked_python_files():
        text = path.read_text(encoding="utf-8")
        if SPDX in "\n".join(text.splitlines()[:5]):
            continue
        if fix:
            path.write_text(HEADER + text, encoding="utf-8")
        else:
            bad.append(str(path.relative_to(ROOT)))
    for pkg in sorted(p.parent for p in (ROOT / "packages").glob("*/pyproject.toml")):
        for name in ("LICENSE", "NOTICE"):
            copy = pkg / name
            if not copy.exists() or copy.read_bytes() != (ROOT / name).read_bytes():
                bad.append(f"{copy.relative_to(ROOT)} (must be an exact copy of /{name})")
    if bad:
        print("Licence header or licence file problems:")
        print("\n".join(f"  {b}" for b in bad))
        print("Run 'python scripts/check_headers.py --fix' to add missing headers.")
        return 1
    print("Licence headers and licence files OK")
    return 0


if __name__ == "__main__":
    sys.exit(main())
