"""Generates a Shorts thumbnail: grabs the highest-highlight-score frame
from the finished render via ffmpeg, then overlays bold hook text with PIL
(stroke + drop shadow, gaming-thumbnail style). YouTube Shorts mostly use
the video's own frames for the feed, but a custom thumbnail still matters
for Shelf/Home placement and Studio's "Videos" grid -- the YouTube Data API
supports thumbnails().set() for channels in good standing.
"""
from __future__ import annotations

import subprocess
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

from core.config import resolve_path
from core.logging_setup import get_logger

log = get_logger("thumbnail.thumbnail_generator")

CANVAS_SIZE = (1080, 1920)
FONT_CANDIDATES = [
    "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",
    "C:/Windows/Fonts/impact.ttf",
    "C:/Windows/Fonts/arialbd.ttf",
]


def _load_font(size: int) -> ImageFont.FreeTypeFont:
    for path in FONT_CANDIDATES:
        if Path(path).exists():
            return ImageFont.truetype(path, size)
    return ImageFont.load_default()


def extract_frame(render_path: Path, timestamp: float, out_path: Path) -> Path:
    out_path.parent.mkdir(parents=True, exist_ok=True)
    cmd = ["ffmpeg", "-y", "-ss", f"{timestamp:.2f}", "-i", str(render_path),
           "-frames:v", "1", "-q:v", "2", str(out_path)]
    proc = subprocess.run(cmd, capture_output=True, timeout=30)
    if proc.returncode != 0:
        raise RuntimeError(f"Frame extraction failed: {proc.stderr.decode(errors='replace')}")
    return out_path


def _wrap_text(text: str, font: ImageFont.FreeTypeFont, max_width: int, draw: ImageDraw.ImageDraw) -> list[str]:
    words = text.split()
    lines: list[str] = []
    current = ""
    for word in words:
        candidate = f"{current} {word}".strip()
        bbox = draw.textbbox((0, 0), candidate, font=font)
        if bbox[2] - bbox[0] > max_width and current:
            lines.append(current)
            current = word
        else:
            current = candidate
    if current:
        lines.append(current)
    return lines


def render_thumbnail(frame_path: Path, hook_text: str, out_path: Path, accent_color: str = "#FFD600") -> Path:
    img = Image.open(frame_path).convert("RGB").resize(CANVAS_SIZE)
    draw = ImageDraw.Draw(img)

    font = _load_font(110)
    text = hook_text.upper().strip("?.! ")
    max_width = CANVAS_SIZE[0] - 100
    lines = _wrap_text(text, font, max_width, draw)[:3]  # cap at 3 lines to avoid overwhelming the frame

    line_heights = [draw.textbbox((0, 0), line, font=font)[3] for line in lines]
    total_height = sum(line_heights) + (len(lines) - 1) * 20
    y = CANVAS_SIZE[1] - total_height - 260  # sit above the safe-zone UI area, per captions.py margins

    for line, lh in zip(lines, line_heights):
        bbox = draw.textbbox((0, 0), line, font=font)
        x = (CANVAS_SIZE[0] - (bbox[2] - bbox[0])) / 2
        # stroke outline for legibility over any gameplay background
        for dx in (-4, 0, 4):
            for dy in (-4, 0, 4):
                draw.text((x + dx, y + dy), line, font=font, fill="black")
        draw.text((x, y), line, font=font, fill=accent_color)
        y += lh + 20

    out_path.parent.mkdir(parents=True, exist_ok=True)
    img.save(out_path, quality=92)
    return out_path


def generate_thumbnail(render_path: Path, best_timestamp: float, hook_text: str,
                        out_dir: Path, accent_color: str = "#FFD600") -> Path:
    frame_path = out_dir / f"{render_path.stem}_frame.jpg"
    extract_frame(render_path, best_timestamp, frame_path)
    thumb_path = out_dir / f"{render_path.stem}_thumb.jpg"
    render_thumbnail(frame_path, hook_text, thumb_path, accent_color=accent_color)
    log.info("Generated thumbnail: %s", thumb_path)
    return thumb_path
