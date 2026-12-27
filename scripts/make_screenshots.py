#!/usr/bin/env python3
"""Render terminal output and report preview to PNG evidence images.

Uses Pillow with a monospace font (Consolas on Windows). Purely local; no
network, no wallet, no engine involvement.
"""
from __future__ import annotations

from pathlib import Path
from PIL import Image, ImageDraw, ImageFont

ROOT = Path(__file__).resolve().parents[1]
RESULTS = ROOT / "results"

FONT_CANDIDATES = [
    r"C:\Windows\Fonts\consola.ttf",
    r"C:\Windows\Fonts\cour.ttf",
]


def load_font(size: int) -> ImageFont.FreeTypeFont:
    for candidate in FONT_CANDIDATES:
        p = Path(candidate)
        if p.exists():
            return ImageFont.truetype(str(p), size)
    return ImageFont.load_default()


def render_text_image(
    lines: list[str],
    out_path: Path,
    title: str,
    width: int = 1400,
    font_size: int = 15,
    max_lines: int | None = None,
    crop_after_header: int | None = None,
    bg: tuple[int, int, int] = (18, 20, 26),
    fg: tuple[int, int, int] = (225, 228, 235),
    title_fg: tuple[int, int, int] = (140, 200, 255),
    accent: tuple[int, int, int] = (34, 40, 52),
) -> None:
    font = load_font(font_size)
    bold = load_font(font_size + 3)
    line_h = int(font_size * 1.42)
    pad = 26
    header_h = 54

    body_lines = list(lines)
    # Optionally drop a long table by keeping the header + first N rows + tail.
    if max_lines is not None and len(body_lines) > max_lines:
        head = body_lines[: max_lines // 2]
        tail = body_lines[-max_lines // 2 :]
        body_lines = head + [f"... ({len(body_lines) - max_lines} lines elided in this rendered preview; see SUMMARY.txt for full output) ..."] + tail

    height = pad * 2 + header_h + len(body_lines) * line_h + 14
    img = Image.new("RGB", (width, height), bg)
    draw = ImageDraw.Draw(img)

    # title bar
    draw.rectangle([0, 0, width, header_h], fill=accent)
    draw.text((pad, 14), title, font=bold, fill=title_fg)

    y = header_h + pad
    for line in body_lines:
        draw.text((pad, y), line, font=font, fill=fg)
        y += line_h

    img.save(out_path, "PNG")
    print(f"wrote {out_path} ({img.size[0]}x{img.size[1]}, {len(body_lines)} lines)")


def read_text_flexible(path: Path) -> list[str]:
    data = path.read_bytes()
    for enc in ("utf-8-sig", "utf-16", "cp1252"):
        try:
            return data.decode(enc).splitlines()
        except UnicodeDecodeError:
            continue
    return data.decode("utf-8", errors="replace").splitlines()


def main() -> int:
    terminal = read_text_flexible(RESULTS / "terminal-output.txt")
    render_text_image(
        terminal,
        RESULTS / "screenshot-terminal.png",
        title="DartLab Genome — causal.estimate LaLonde field test — terminal output",
        width=1520,
        font_size=14,
        max_lines=44,
    )

    report_lines = (ROOT / "REPORT.md").read_text(encoding="utf-8").splitlines()
    render_text_image(
        report_lines,
        RESULTS / "screenshot-report.png",
        title="REPORT.md preview — PoIDH Base bounty #1618",
        width=1400,
        font_size=13,
        max_lines=46,
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
