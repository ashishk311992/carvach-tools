# Copyright 2026 CarVach
# SPDX-License-Identifier: Apache-2.0
"""Self-contained HTML report: summary, findings, clusters, timeline and file table.

The page has no external assets, scripts or network references, so it can be
mailed or archived alongside the logs.
"""

from __future__ import annotations

import datetime as dt
import html
import os
from pathlib import Path
from typing import Any

import polars as pl

from carvach_log_analyser import __version__
from carvach_log_analyser.cluster import assign_clusters, rank_clusters
from carvach_log_analyser.detect import SEVERITY_ORDER, summarise_findings
from carvach_log_analyser.summary import summarise

SEV_COLOURS = {"critical": "#b42318", "error": "#d9480f", "warning": "#b08800", "info": "#3b6fb6"}

CSS = """
:root{--fg:#1d2433;--muted:#5b6475;--line:#e3e6ec;--bg:#ffffff;--soft:#f6f7f9}
@media (prefers-color-scheme:dark){:root{--fg:#e8eaf0;--muted:#a3abba;--line:#2e3442;--bg:#14171d;--soft:#1b1f27}}
*{box-sizing:border-box}body{font:14px/1.45 system-ui,-apple-system,Segoe UI,Roboto,sans-serif;color:var(--fg);
background:var(--bg);margin:0;padding:24px 32px;max-width:1400px}
h1{font-size:22px;margin:0 0 4px}
h2{font-size:17px;margin:32px 0 8px;padding-bottom:4px;border-bottom:1px solid var(--line)}
.muted{color:var(--muted)}.tiles{display:flex;gap:12px;flex-wrap:wrap;margin:16px 0}
.tile{background:var(--soft);border:1px solid var(--line);border-radius:8px;padding:10px 14px;min-width:130px}
.tile b{display:block;font-size:22px}table{border-collapse:collapse;width:100%;font-size:13px}
th,td{text-align:left;padding:5px 8px;border-bottom:1px solid var(--line);vertical-align:top}
th{background:var(--soft);font-weight:600;position:sticky;top:0}td.num{text-align:right;font-variant-numeric:tabular-nums}
code{font:12px ui-monospace,SFMono-Regular,Menlo,monospace;word-break:break-all}
.sev{display:inline-block;padding:1px 7px;border-radius:10px;color:#fff;font-size:12px}
a{color:inherit}details{margin:8px 0}summary{cursor:pointer;color:var(--muted)}
svg text{fill:var(--muted);font-size:11px}
"""


def _e(value: Any) -> str:
    return html.escape("" if value is None else str(value))


def _t(value: Any) -> str:
    if isinstance(value, dt.datetime):
        return value.strftime("%Y-%m-%d %H:%M:%S")
    return _e(value)


def _sev(severity: str) -> str:
    return f'<span class="sev" style="background:{SEV_COLOURS.get(severity, "#666")}">{_e(severity)}</span>'


def _link(root: str, ref: str, out_dir: Path) -> str:
    """Link 'file:record' back to the source file, relative to the report."""
    if not ref or ":" not in ref:
        return _e(ref)
    rel, record = ref.rsplit(":", 1)
    target = Path(root) / rel if root else Path(rel)
    try:
        href = os.path.relpath(target, out_dir)
    except ValueError:
        href = target.as_posix()
    return f'<a href="{_e(Path(href).as_posix())}" title="{_e(target)}"><code>{_e(rel)}</code></a>:{_e(record)}'


def _table(headers: list[str], rows: list[list[str]], numeric: set[int] | None = None) -> str:
    numeric = numeric or set()
    head = "".join(f"<th>{_e(h)}</th>" for h in headers)
    body = "".join(
        "<tr>"
        + "".join(f'<td class="num">{c}</td>' if i in numeric else f"<td>{c}</td>" for i, c in enumerate(r))
        + "</tr>"
        for r in rows
    )
    return f"<table><thead><tr>{head}</tr></thead><tbody>{body}</tbody></table>"


def _timeline(findings: pl.DataFrame, files: list[str], width: int = 1100) -> str:
    f = findings.filter(pl.col("ts").is_not_null())
    if f.height == 0 or not files:
        return '<p class="muted">No timed findings to plot.</p>'
    lanes = files[:40]
    t0 = f["ts"].min()
    t1 = f["ts"].max()
    assert isinstance(t0, dt.datetime) and isinstance(t1, dt.datetime)
    span = max((t1 - t0).total_seconds(), 1.0)
    left, lane_h, top = 220, 18, 20
    height = top + lane_h * len(lanes) + 30
    plot_w = width - left - 20
    parts = [
        f'<svg role="img" aria-label="Findings over time by file" width="{width}" height="{height}" '
        f'viewBox="0 0 {width} {height}" xmlns="http://www.w3.org/2000/svg">'
    ]
    for i, name in enumerate(lanes):
        y = top + i * lane_h
        short = name if len(name) <= 32 else "…" + name[-31:]
        parts.append(f'<text x="{left - 8}" y="{y + 12}" text-anchor="end">{_e(short)}</text>')
        parts.append(
            f'<line x1="{left}" y1="{y + lane_h / 2}" x2="{left + plot_w}" y2="{y + lane_h / 2}" '
            'stroke="currentColor" stroke-opacity="0.12"/>'
        )
    lane_of = {n: i for i, n in enumerate(lanes)}
    ranked = f.with_columns(pl.col("severity").replace_strict(SEVERITY_ORDER, default=0).alias("_r")).sort("_r")
    for row in ranked.iter_rows(named=True):
        if row["source_file"] not in lane_of:
            continue
        cx = left + (row["ts"] - t0).total_seconds() / span * plot_w
        cy = top + lane_of[row["source_file"]] * lane_h + lane_h / 2
        colour = SEV_COLOURS.get(row["severity"], "#666")
        tip = _e(f"{row['ts']:%Y-%m-%d %H:%M:%S} {row['severity']}: {row['title']}")
        parts.append(
            f'<circle cx="{cx:.1f}" cy="{cy:.1f}" r="4" fill="{colour}" fill-opacity="0.85">'
            f"<title>{tip}</title></circle>"
        )
    ybase = top + lane_h * len(lanes) + 16
    parts.append(f'<text x="{left}" y="{ybase}">{_e(f"{t0:%Y-%m-%d %H:%M}")} UTC</text>')
    parts.append(f'<text x="{left + plot_w}" y="{ybase}" text-anchor="end">{_e(f"{t1:%Y-%m-%d %H:%M}")} UTC</text>')
    parts.append("</svg>")
    note = f'<p class="muted">Showing the first 40 of {len(files)} files.</p>' if len(files) > 40 else ""
    return "".join(parts) + note


def build_report(
    events: pl.DataFrame,
    meta: dict[str, Any],
    findings: pl.DataFrame,
    out_path: Path,
    title: str = "Log analysis report",
    top_clusters: int = 30,
    max_findings: int = 500,
) -> str:
    out_dir = out_path.resolve().parent
    root = str(meta.get("root", ""))
    summary = summarise(events)
    grouped = summarise_findings(findings)
    clusters = rank_clusters(assign_clusters(events)).head(top_clusters)

    sev_counts = {s: findings.filter(pl.col("severity") == s).height for s in SEVERITY_ORDER}
    tiles = [
        ("Events", f"{summary['events']:,}"),
        ("Files", str(summary["files"])),
        ("Findings", f"{findings.height:,}"),
        ("Critical", str(sev_counts["critical"])),
        ("Errors", str(sev_counts["error"])),
        ("Warnings", str(sev_counts["warning"])),
        ("Failure clusters", str(clusters.height)),
    ]
    out = [
        '<!DOCTYPE html><html lang="en"><head><meta charset="utf-8">',
        f'<meta name="viewport" content="width=device-width,initial-scale=1"><title>{_e(title)}</title>',
        f"<style>{CSS}</style></head><body>",
        f"<h1>{_e(title)}</h1>",
        f'<p class="muted">Generated by carvach-log-analyser {_e(__version__)} · '
        f"{_e(summary['start'] or '?')} to {_e(summary['end'] or '?')} (UTC)</p>",
        '<div class="tiles">' + "".join(f'<div class="tile"><b>{v}</b>{_e(k)}</div>' for k, v in tiles) + "</div>",
        "<h2>Findings</h2>",
    ]
    if grouped.height:
        out.append(
            _table(
                ["Severity", "Finding", "Category", "Count", "Files", "First seen", "Last seen", "Example"],
                [
                    [
                        _sev(r["severity"]),
                        _e(r["title"]),
                        _e(r["category"]),
                        str(r["findings"]),
                        str(r["files"]),
                        _t(r["first"]),
                        _t(r["last"]),
                        _link(root, r["example"], out_dir),
                    ]
                    for r in grouped.iter_rows(named=True)
                ],
                numeric={3, 4},
            )
        )
        shown = findings.head(max_findings)
        out.append(
            f"<details><summary>All findings ({findings.height:,}"
            f"{', first ' + str(max_findings) + ' shown' if findings.height > max_findings else ''})"
            "</summary>"
        )
        out.append(
            _table(
                ["Time", "Severity", "Finding", "Detail", "Source"],
                [
                    [
                        _t(r["ts"]),
                        _sev(r["severity"]),
                        _e(r["title"]),
                        f"<code>{_e(r['detail'])}</code>",
                        _link(root, f"{r['source_file']}:{r['record']}", out_dir),
                    ]
                    for r in shown.iter_rows(named=True)
                ],
            )
        )
        out.append("</details>")
    else:
        out.append('<p class="muted">No findings.</p>')

    out.append("<h2>Timeline</h2>")
    out.append(_timeline(findings, summary["by_file"]["source_file"].to_list()))

    out.append("<h2>Failure clusters</h2>")
    out.append(
        '<p class="muted">Warning, error and fatal log lines grouped by template. '
        "<code>&lt;*&gt;</code> marks a variable part. Ranked by number of files, then lines.</p>"
    )
    if clusters.height:
        out.append(
            _table(
                ["Cluster", "Template", "Lines", "Files", "Worst level", "Apps", "First seen", "Example"],
                [
                    [
                        f"<code>{_e(r['cluster'])}</code>",
                        f"<code>{_e(r['template'])}</code>",
                        str(r["count"]),
                        str(r["files"]),
                        _e(r["worst_level"]),
                        _e(r["apps"]),
                        _t(r["first"]),
                        _link(root, r["example"], out_dir),
                    ]
                    for r in clusters.iter_rows(named=True)
                ],
                numeric={2, 3},
            )
        )
    else:
        out.append('<p class="muted">No warning or error log lines.</p>')

    out.append("<h2>Files</h2>")
    files = summary["by_file"]
    out.append(
        _table(
            ["File", "Type", "Events", "Errors", "Warnings", "Start", "End", "First error", "Last error"],
            [
                [
                    _link(root, f"{r['source_file']}:1", out_dir).rsplit(":", 1)[0],
                    _e(r["type"]),
                    f"{r['events']:,}",
                    str(r["errors"]),
                    str(r["warnings"]),
                    _t(r["start"]),
                    _t(r["end"]),
                    (f"{_t(r['first_error_ts'])} <code>{_e(r['first_error'])}</code>" if r.get("first_error") else ""),
                    (f"{_t(r['last_error_ts'])} <code>{_e(r['last_error'])}</code>" if r.get("last_error") else ""),
                ]
                for r in files.iter_rows(named=True)
            ],
            numeric={2, 3, 4},
        )
    )
    errs = [f for f in meta.get("files", []) if f.get("error")]
    if errs:
        out.append("<h2>Files that could not be read</h2>")
        out.append(
            _table(
                ["File", "Format", "Error"],
                [[f"<code>{_e(f['path'])}</code>", _e(f["kind"]), _e(f["error"])] for f in errs],
            )
        )
    out.append(
        '<p class="muted" style="margin-top:32px">Report generated offline. '
        "No data left this machine.</p></body></html>"
    )
    page = "".join(out)
    out_path.write_text(page, encoding="utf-8")
    return page
