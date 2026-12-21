# Copyright 2026 CarVach
# SPDX-License-Identifier: Apache-2.0
from __future__ import annotations

from pathlib import Path
from typing import Any

import polars as pl
import pytest

from carvach_log_analyser.detect import (
    Rule,
    RuleError,
    detect_can_gaps,
    find_issues,
    load_rules,
    packaged_rule_sets,
    summarise_findings,
)


def test_packaged_rules_load() -> None:
    assert {"builtin", "demo-dbc"} <= set(packaged_rule_sets())
    for name in packaged_rule_sets():
        assert load_rules(name)


@pytest.mark.parametrize(
    ("raw", "msg"),
    [
        ({"type": "log_pattern", "title": "x"}, "needs 'id'"),
        ({"id": "a", "type": "nope", "title": "x"}, "unknown type"),
        ({"id": "a", "type": "log_pattern", "title": "x"}, "needs 'pattern'"),
        ({"id": "a", "type": "log_pattern", "title": "x", "pattern": "("}, "bad pattern"),
        ({"id": "a", "type": "log_pattern", "title": "x", "pattern": "a", "severity": "meh"}, "severity"),
        ({"id": "a", "type": "signal_threshold", "title": "x"}, "needs 'signal'"),
        ({"id": "a", "type": "signal_threshold", "title": "x", "signal": "S"}, "needs 'op'"),
        ({"id": "a", "type": "signal_spread", "title": "x", "signal": "S", "op": ">", "value": 1}, "minus"),
    ],
)
def test_rule_validation(raw: dict, msg: str) -> None:
    with pytest.raises(RuleError, match=msg):
        Rule.from_dict(raw, "test")


def test_rule_file_errors(tmp_path: Path) -> None:
    p = tmp_path / "r.yaml"
    p.write_text("rules: {}\n")
    with pytest.raises(RuleError, match="rules"):
        load_rules(p)
    p.write_text(
        "rules:\n  - id: mine\n    type: log_pattern\n    pattern: 'flash (?P<x>\\w+)'\n    title: 'Flash {x}'\n"
    )
    assert load_rules(p)[0].title == "Flash {x}"


def test_log_rules_and_levels(log_events: Any) -> None:
    ev = log_events(
        [
            (0, "media", "error", "Process media (pid 12) exited on signal 11"),
            (1, "hmi", "warn", "Telltale ON: brake"),
            (2, "upd", "error", "flash write failed"),
            (3, "upd", "info", "all good"),
            (4, "diag", "info", "DTC U0100 stored"),
        ]
    )
    f = find_issues(ev, {})
    titles = dict(zip(f["title"].to_list(), f["category"].to_list(), strict=True))
    assert titles["Process crash"] == "crash"
    assert titles["Telltale on: brake"] == "telltale"
    assert titles["Error log from upd"] == "log_error"
    assert titles["DTC U0100 reported"] == "dtc"
    # The crash line matched a rule, so it is not reported again as a plain error line.
    assert f.filter(pl.col("record") == 1).height == 1
    grouped = summarise_findings(f)
    assert grouped["severity"][0] == "critical"
    assert find_issues(ev, {}, rules=[]).filter(pl.col("category") == "log_error").height == 2


def test_can_gap_single_message_and_bus(log_events: Any, can_events: Any) -> None:
    ev = can_events({0x101: 0.1, 0x102: 0.1, 0x301: 1.0}, 120.0, gaps=[(20.0, 21.0, 0x101), (60.0, 63.0, None)])
    f = detect_can_gaps(ev)
    single = f.filter(pl.col("category") == "can_gap")
    bus = f.filter(pl.col("category") == "can_bus_gap")
    assert single.height == 1 and "MSG_101" in single["title"][0]
    assert bus.height == 1 and bus["count"][0] == 3
    # Recording breaks longer than the session break are not faults.
    assert detect_can_gaps(can_events({0x101: 0.1}, 100, [(10, 60, None)])).height == 0
    assert detect_can_gaps(log_events([(0, "a", "info", "x")])).height == 0


def test_signal_rules_on_generated_data(faulty_events: Path) -> None:
    from carvach_log_analyser.schema import read_events

    df, meta = read_events(faulty_events)
    rules = load_rules("builtin") + load_rules("demo-dbc")
    f = find_issues(df, meta, rules)
    cats = set(f["category"])
    assert {"signal_range", "can_gap", "crash", "power", "dtc"} <= cats
    dtc = f.filter(pl.col("rule_id") == "dtc-on-can")
    assert set(dtc["title"]) >= {"DTC P0562 reported on CAN", "DTC C1A20 reported on CAN"}
