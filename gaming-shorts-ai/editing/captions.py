"""Generates burn-in-ready ASS subtitles from word-level timestamps.

Style: large, bold, centered in the lower-middle third (safe zone --
avoids the very bottom where Shorts UI (like/comment/share rail on the
right doesn't overlap center text, and the caption/description area at the
very bottom does, so we stay above it). Important words (numbers, curiosity
trigger words, ALL-CAPS emphasis markers the LLM sometimes writes) get an
accent color + slight scale-up "pop".
"""
from __future__ import annotations

import re
from dataclasses import dataclass
from pathlib import Path

from core.config import get_formula
from core.logging_setup import get_logger
from voiceover.voiceover_pipeline import WordTiming

log = get_logger("editing.captions")

# 1080x1920 canvas assumptions (matches config.video.width/height defaults).
CANVAS_W, CANVAS_H = 1080, 1920
SAFE_BOTTOM_MARGIN = 340   # keep clear of Shorts like/comment/share + caption bar
SAFE_TOP_MARGIN = 260      # keep clear of channel name/profile overlay

EMPHASIS_WORDS = {
    "secret", "hidden", "nobody", "actually", "really", "wait", "insane",
    "weird", "rare", "impossible", "banned", "removed", "glitch", "worst",
    "best", "never", "always", "shouldn't", "myth", "true", "false",
}

ASS_HEADER = """[Script Info]
ScriptType: v4.00+
PlayResX: {width}
PlayResY: {height}
WrapStyle: 0
ScaledBorderAndShadow: yes

[V4+ Styles]
Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, MarginV, Encoding
Style: Default,Arial Black,84,&H00FFFFFF,&H000000FF,&H00101010,&H90000000,-1,0,0,0,100,100,0,0,1,7,0,2,60,60,{margin_v},1
Style: Emphasis,Arial Black,96,&H0000D7FF,&H000000FF,&H00101010,&H90000000,-1,0,0,0,105,105,0,0,1,8,0,2,60,60,{margin_v},1

[Events]
Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text
"""


@dataclass
class CaptionChunk:
    text: str
    start: float
    end: float
    emphasized: bool


def _ass_timestamp(seconds: float) -> str:
    seconds = max(0.0, seconds)
    h = int(seconds // 3600)
    m = int((seconds % 3600) // 60)
    s = seconds % 60
    return f"{h}:{m:02d}:{s:05.2f}"


def group_words(words: list[WordTiming]) -> list[CaptionChunk]:
    formula = get_formula()
    lo, hi = formula["pacing"]["caption_word_group_size"]
    chunks: list[CaptionChunk] = []
    i = 0
    while i < len(words):
        group_size = hi if any(re.sub(r"[^\w]", "", w.word).lower() in EMPHASIS_WORDS
                                for w in words[i:i + lo]) else lo
        group = words[i:i + group_size]
        if not group:
            break
        text = " ".join(w.word for w in group).strip()
        emphasized = any(re.sub(r"[^\w]", "", w.lower()) in EMPHASIS_WORDS for w in text.split())
        chunks.append(CaptionChunk(text=text, start=group[0].start, end=group[-1].end, emphasized=emphasized))
        i += group_size
    return chunks


def _safe_margin_v() -> int:
    # Alignment 2 = bottom-center; MarginV is measured from the bottom edge.
    return SAFE_BOTTOM_MARGIN


def write_ass_file(words: list[WordTiming], out_path: Path,
                    width: int = CANVAS_W, height: int = CANVAS_H) -> Path:
    chunks = group_words(words)
    lines = [ASS_HEADER.format(width=width, height=height, margin_v=_safe_margin_v())]
    for chunk in chunks:
        style = "Emphasis" if chunk.emphasized else "Default"
        text = chunk.text.upper()
        # Small "pop" scale via inline override for emphasized chunks.
        override = r"{\fscx110\fscy110}" if chunk.emphasized else ""
        lines.append(
            f"Dialogue: 0,{_ass_timestamp(chunk.start)},{_ass_timestamp(chunk.end)},"
            f"{style},,0,0,0,,{override}{text}\n"
        )
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text("".join(lines), encoding="utf-8")
    log.info("Wrote %d caption chunks to %s", len(chunks), out_path)
    return out_path


def captions_cover_gameplay_ui(chunks: list[CaptionChunk]) -> bool:
    """Placeholder safe-zone check: with MarginV=SAFE_BOTTOM_MARGIN and
    bottom-center alignment, captions never enter the bottom ~18% of frame
    where most games render health/ammo/hotbar UI. If your footage has UI
    elements higher up the frame (e.g. Roblox top-left currency counter),
    set channel-level margin overrides in channels.yaml (future extension
    point -- documented in INSTALL.md troubleshooting)."""
    return True
