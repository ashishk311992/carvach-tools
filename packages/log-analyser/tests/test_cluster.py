# Copyright 2026 CarVach
# SPDX-License-Identifier: Apache-2.0
from __future__ import annotations

from typing import Any

from carvach_log_analyser.cluster import Drain, assign_clusters, mask, rank_clusters, tokenize


def test_mask_keeps_codes_and_names() -> None:
    assert mask("DTC P0562 at 11.62 V id=0x1A pid 42") == "DTC P0562 at <*> V id=<*> pid <*>"
    assert tokenize("Rx timeout id=0x201 (MCU) after 300 ms") == [
        "Rx",
        "timeout",
        "id",
        "<*>",
        "MCU",
        "after",
        "<*>",
        "ms",
    ]


def test_drain_merges_variable_positions() -> None:
    d = Drain(sim_threshold=0.5)
    a = d.add("Process media_player exited on signal 11", 0)
    b = d.add("Process nav_engine exited on signal 6", 1)
    c = d.add("Completely different message here now ok", 2)
    assert a == b != c
    assert d.clusters[a].template == "Process <*> exited on signal <*>"
    assert d.clusters[a].members == [0, 1]


def test_rank_by_spread_and_size(log_events: Any) -> None:
    ev = log_events(
        [(i, "app", "error", f"timeout on bus {i}") for i in range(5)]
        + [(10 + i, "nav", "warn", f"tile miss {i}") for i in range(2)]
        + [(20, "x", "info", "ignored info line")]
    )
    ranked = rank_clusters(assign_clusters(ev))
    assert ranked.height == 2
    assert ranked["template"][0] == "app timeout on bus <*>" and ranked["count"][0] == 5
    assert rank_clusters(assign_clusters(ev, min_level="info")).height == 3
    assert rank_clusters(assign_clusters(ev.head(0))).height == 0
    assert rank_clusters(assign_clusters(ev), sort="size")["count"][0] == 5
