# Copyright 2026 CarVach
# SPDX-License-Identifier: Apache-2.0
"""MkDocs hook: fix links in site pages that include root files.

Root files such as ARCHITECTURE.md link to ``docs/...`` paths and to other root
files. Inside the docs site those targets live elsewhere, so rewrite them. Links
to files that exist only in the repository (CLAUDE.md, source folders) become
plain text naming the path.
"""

from __future__ import annotations

import re
from pathlib import Path
from typing import Any

ROOT_PAGES = {
    "ARCHITECTURE.md": "architecture.md",
    "ROADMAP.md": "roadmap.md",
    "CHANGELOG.md": "changelog.md",
    "CONTRIBUTING.md": "contributing.md",
    "DEPENDENCIES.md": "dependencies.md",
    "SECURITY.md": "security.md",
}
LINK = re.compile(r"\[([^\]]+)\]\(([^)#\s]+)(#[^)]*)?\)")


def rewrite_links(markdown: str) -> str:
    def repl(m: re.Match[str]) -> str:
        text, target, anchor = m.group(1), m.group(2), m.group(3) or ""
        if "://" in target or target.startswith("mailto:"):
            return m.group(0)
        if target.startswith("docs/"):
            return f"[{text}]({target[len('docs/') :]}{anchor})"
        if target in ROOT_PAGES:
            return f"[{text}]({ROOT_PAGES[target]}{anchor})"
        if text.strip("`") == target:
            return f"`{target}` (in the repository)"
        return f"{text} (`{target}` in the repository)"

    return LINK.sub(repl, markdown)


INCLUDE = re.compile(r'^--8<-- "([A-Z_]+\.md)"\s*$', re.M)


def on_page_markdown(markdown: str, page: Any, config: Any, **_: Any) -> str:
    """Inline ``--8<-- "ROOT.md"`` includes, then rewrite their links."""
    if page.file.src_uri not in ROOT_PAGES.values():
        return markdown
    root = Path(config["config_file_path"]).parent

    def include(m: re.Match[str]) -> str:
        return (root / m.group(1)).read_text(encoding="utf-8")

    return rewrite_links(INCLUDE.sub(include, markdown))
