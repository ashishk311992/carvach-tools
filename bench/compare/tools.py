# Copyright 2026 CarVach
# SPDX-License-Identifier: Apache-2.0
"""One function per tool under test. Each runs in its own process (see run.py), does the
work, and prints one JSON line: how many frames or messages it decoded and how long the
work itself took (interpreter start-up and imports excluded, so short runs stay fair).

    python tools.py TOOL INPUT [DBC]
"""

from __future__ import annotations

import json
import os
import sys
import time
from pathlib import Path


def _files(path: str, pattern: str) -> list[Path]:
    p = Path(path)
    return sorted(p.glob(pattern)) if p.is_dir() else [p]


def cantools_candump(path: str, dbc: str) -> tuple[int, float]:
    """The usual Python script: python-can reads the log, cantools decodes each frame."""
    import can
    import cantools

    db = cantools.database.load_file(dbc, strict=False)
    known = {m.frame_id for m in db.messages}
    start = time.perf_counter()
    n = 0
    for f in _files(path, "*.log"):
        for msg in can.LogReader(str(f)):
            n += 1
            if msg.arbitration_id in known:
                # Plain try/except: contextlib.suppress costs time per frame and would slow cantools down.
                try:  # noqa: SIM105
                    db.decode_message(msg.arbitration_id, msg.data, decode_choices=False, allow_truncated=True)
                except Exception:
                    pass
    return n, time.perf_counter() - start


def asammdf_mf4(path: str, dbc: str) -> tuple[int, float]:
    """asammdf's bus-logging decode of MF4 files with a DBC (signals as numpy arrays)."""
    from asammdf import MDF

    start = time.perf_counter()
    n = 0
    for f in _files(path, "*.mf4"):
        with MDF(str(f)) as mdf:
            out = mdf.extract_bus_logging({"CAN": [(dbc, 0)]})
            n += sum(len(out.get_master(i)) for i in range(len(out.groups)))
            out.close()
    return n, time.perf_counter() - start


def cvlog(path: str, dbc: str | None) -> tuple[int, float]:
    """cvlog's ingest into its event table (Rust or Python readers, by CVLOG_PURE_PYTHON)."""
    from carvach_log_analyser.ingest import ingest

    start = time.perf_counter()
    result = ingest([path], [dbc] if dbc else None)
    return result.events.height, time.perf_counter() - start


TOOLS = {"cantools": cantools_candump, "asammdf": asammdf_mf4, "cvlog": cvlog}

if __name__ == "__main__":
    tool, path, *rest = sys.argv[1:]
    n, secs = TOOLS[tool](path, *(rest or [None]))
    print(
        json.dumps({"tool": tool, "items": n, "work_s": secs, "pure_python": bool(os.environ.get("CVLOG_PURE_PYTHON"))})
    )
