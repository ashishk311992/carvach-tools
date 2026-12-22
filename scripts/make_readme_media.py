# Copyright 2026 CarVach
# SPDX-License-Identifier: Apache-2.0
"""Render the README media: a terminal GIF of the quick start and report screenshots.

Usage (maintainers only, not part of CI):

    uv run --with pillow --with playwright python -m playwright install chromium
    uv run --with pillow --with playwright python scripts/make_readme_media.py

It runs the real quick start with seed 42 in a temporary folder, records each
command's output and draws it frame by frame, so the GIF always shows what the
current code prints. Output goes to docs/assets/.
"""

from __future__ import annotations

import os
import shutil
import subprocess
import sys
import tempfile
from dataclasses import dataclass
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont
from rich.console import Console
from rich.text import Text

ROOT = Path(__file__).resolve().parents[1]
ASSETS = ROOT / "docs" / "assets"

COLS, ROWS = 150, 34
FONT_SIZE = 14
PAD, BAR = 18, 34
BG, FG, DIM, PROMPT = (13, 17, 23), (230, 237, 243), (125, 133, 144), (63, 185, 80)
FONT_CANDIDATES = [
    "/System/Library/Fonts/Menlo.ttc",
    "/usr/share/fonts/truetype/dejavu/DejaVuSansMono.ttf",
]


@dataclass
class Step:
    shown: str  # command as typed on screen
    argv: list[str]
    max_lines: int = 40
    hold_ms: int = 2200


STEPS = [
    Step(
        "cvsynth new-scenario city-ev --out scenarios/city.yaml",
        ["cvsynth", "new-scenario", "city-ev", "--out", "scenarios/city.yaml"],
        hold_ms=600,
    ),
    Step(
        "cvsynth generate scenarios/city.yaml --seed 42 --out data/",
        ["cvsynth", "generate", "scenarios/city.yaml", "--seed", "42", "--out", "data/"],
    ),
    Step(
        "cvlog ingest data/can data/dlt --dbc data/demo.dbc --out events.parquet",
        ["cvlog", "ingest", "data/can", "data/dlt", "--dbc", "data/demo.dbc", "--out", "events.parquet"],
    ),
    Step(
        "cvlog findings events.parquet --rules demo-dbc",
        ["cvlog", "findings", "events.parquet", "--rules", "demo-dbc"],
        max_lines=17,
        hold_ms=4000,
    ),
    Step(
        "cvlog clusters events.parquet --top 5",
        ["cvlog", "clusters", "events.parquet", "--top", "5"],
        max_lines=22,
        hold_ms=4000,
    ),
    Step(
        "cvlog report events.parquet --rules demo-dbc --out report.html",
        ["cvlog", "report", "events.parquet", "--rules", "demo-dbc", "--out", "report.html"],
        hold_ms=5000,
    ),
]

Cell = tuple[str, tuple[int, int, int], bool]
Line = list[Cell]


def load_fonts() -> tuple[ImageFont.FreeTypeFont, ImageFont.FreeTypeFont]:
    for path in FONT_CANDIDATES:
        if Path(path).exists():
            regular = ImageFont.truetype(path, FONT_SIZE, index=0)
            try:
                bold = ImageFont.truetype(path, FONT_SIZE, index=1)
            except OSError:
                bold = regular
            return regular, bold
    sys.exit("No monospace font found; edit FONT_CANDIDATES.")


def run(step: Step, cwd: Path, env: dict[str, str]) -> str:
    exe = shutil.which(step.argv[0])
    if exe is None:
        sys.exit(f"{step.argv[0]} not found; run this script with 'uv run'.")
    done = subprocess.run([exe, *step.argv[1:]], cwd=cwd, env=env, capture_output=True, text=True, check=True)
    return done.stdout + done.stderr


def to_lines(ansi: str, console: Console, max_lines: int) -> list[Line]:
    lines: list[Line] = []
    for raw in ansi.rstrip("\n").split("\n"):
        line: Line = []
        for seg in Text.from_ansi(raw).render(console):
            style = seg.style
            colour = FG
            if style is not None and style.color is not None and not style.color.is_default:
                colour = tuple(style.color.get_truecolor())  # type: ignore[assignment]
            if style is not None and style.dim:
                colour = DIM
            bold = bool(style and style.bold)
            line.extend((ch, colour, bold) for ch in seg.text)
        lines.append(line[:COLS])
    if len(lines) > max_lines:
        lines = [*lines[:max_lines], [(c, DIM, False) for c in "  …"]]
    return lines


def plain(text: str, colour: tuple[int, int, int] = FG) -> Line:
    return [(c, colour, False) for c in text]


class Recorder:
    def __init__(self) -> None:
        self.font, self.bold = load_fonts()
        _, top, _, bottom = self.font.getbbox("M")
        self.cw = self.font.getlength("M")
        self.ch = int((bottom - top) * 1.55)
        self.width = int(PAD * 2 + self.cw * COLS)
        self.height = PAD * 2 + BAR + self.ch * ROWS
        self.screen: list[Line] = [[]]
        self.frames: list[Image.Image] = []
        self.durations: list[int] = []

    def frame(self, ms: int) -> None:
        img = Image.new("RGB", (self.width, self.height), BG)
        d = ImageDraw.Draw(img)
        d.rectangle([0, 0, self.width, BAR], fill=(22, 27, 34))
        for i, c in enumerate([(255, 95, 86), (255, 189, 46), (39, 201, 63)]):
            x = PAD + i * 22
            d.ellipse([x, BAR // 2 - 6, x + 12, BAR // 2 + 6], fill=c)
        d.text((self.width / 2, BAR / 2), "carvach-tools quick start", fill=DIM, font=self.font, anchor="mm")
        for row, line in enumerate(self.screen[-ROWS:]):
            y = BAR + PAD + row * self.ch
            for col, (char, colour, bold) in enumerate(line):
                if char != " ":
                    d.text((PAD + col * self.cw, y), char, fill=colour, font=self.bold if bold else self.font)
        self.frames.append(img)
        self.durations.append(ms)

    def type_command(self, cmd: str) -> None:
        self.screen[-1] = plain("$ ", PROMPT)
        self.frame(500)
        for i in range(0, len(cmd), 3):
            self.screen[-1] = plain("$ ", PROMPT) + plain(cmd[: i + 3])
            self.frame(45)
        self.frame(350)

    def output(self, lines: list[Line], hold_ms: int) -> None:
        for i in range(0, len(lines), 4):
            self.screen.extend(lines[i : i + 4])
            self.frame(40)
        self.screen.append([])
        self.frame(hold_ms)

    def save(self, path: Path) -> None:
        pal = [f.convert("P", palette=Image.Palette.ADAPTIVE, colors=64) for f in self.frames]
        pal[0].save(
            path, save_all=True, append_images=pal[1:], duration=self.durations, loop=0, optimize=True, disposal=1
        )


def screenshots(report: Path) -> None:
    from playwright.sync_api import sync_playwright

    with sync_playwright() as p:
        browser = p.chromium.launch()
        page = browser.new_page(viewport={"width": 1280, "height": 860}, device_scale_factor=2)
        page.goto(report.as_uri())
        page.screenshot(path=ASSETS / "report-findings.png")
        page.locator("h2", has_text="Failure clusters").evaluate("h => h.scrollIntoView()")
        page.screenshot(path=ASSETS / "report-clusters.png")
        browser.close()


def main() -> None:
    ASSETS.mkdir(parents=True, exist_ok=True)
    env = {**os.environ, "COLUMNS": str(COLS), "FORCE_COLOR": "1", "TERM": "xterm-256color"}
    console = Console(width=COLS, color_system="truecolor", force_terminal=True)
    rec = Recorder()
    with tempfile.TemporaryDirectory() as tmp:
        work = Path(tmp)
        for step in STEPS:
            out = run(step, work, env)
            rec.type_command(step.shown)
            rec.output(to_lines(out, console, step.max_lines), step.hold_ms)
        rec.save(ASSETS / "quickstart.gif")
        screenshots(work / "report.html")
    for name in ("quickstart.gif", "report-findings.png", "report-clusters.png"):
        size = (ASSETS / name).stat().st_size / 1024
        print(f"Wrote docs/assets/{name} ({size:,.0f} KiB)")


if __name__ == "__main__":
    main()
