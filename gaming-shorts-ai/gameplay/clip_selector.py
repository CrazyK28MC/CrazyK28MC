"""Maps script beats -> concrete gameplay clip selections (file + in/out
timestamps), using the CV highlight scores from cv_analyzer so escalation/
surprise beats land on the most eventful footage available, while hook/setup
still get *something* watchable rather than dead time.
"""
from __future__ import annotations

import random
from dataclasses import dataclass

from core.logging_setup import get_logger
from gameplay.cv_analyzer import FootageAnalysis, HighlightWindow, analyze_footage
from gameplay.footage_library import list_footage

log = get_logger("gameplay.clip_selector")

# Escalation/surprise beats get first pick of the highest-scoring windows;
# hook/setup/payoff get slightly relaxed but still ranked selection.
BEAT_PRIORITY = {"surprise": 0, "escalation": 1, "payoff": 2, "hook": 3, "setup": 4}


@dataclass
class ClipSelection:
    beat: str
    beat_text: str
    file_path: str
    start: float
    end: float
    highlight_score: float


class InsufficientFootageError(RuntimeError):
    pass


def select_clips(game: str, beats: list, est_duration_seconds: float,
                  min_clip_seconds: float = 1.2) -> list[ClipSelection]:
    """`beats` is a list of scripting.script_generator.ScriptBeat."""
    files = list_footage(game=game)
    if not files:
        raise InsufficientFootageError(
            f"No gameplay footage found for '{game}' in gameplay_footage/{game}/. "
            f"Add at least one recorded/licensed clip before producing this video."
        )

    analyses = analyze_footage(files)
    if not analyses:
        raise InsufficientFootageError(f"Footage for '{game}' failed CV analysis; check logs.")

    all_windows: list[tuple[str, HighlightWindow]] = []
    for path, analysis in analyses.items():
        for w in analysis.windows:
            all_windows.append((path, w))
    all_windows.sort(key=lambda pw: pw[1].score, reverse=True)

    used_ranges: dict[str, list[tuple[float, float]]] = {}

    def overlaps_used(path: str, start: float, end: float) -> bool:
        for u_start, u_end in used_ranges.get(path, []):
            if start < u_end and end > u_start:
                return True
        return False

    ordered_beats = sorted(enumerate(beats), key=lambda ib: BEAT_PRIORITY.get(ib[1].beat, 9))

    selections: dict[int, ClipSelection] = {}
    for orig_idx, beat in ordered_beats:
        beat_duration = max((beat.end_pct - beat.start_pct) * est_duration_seconds, min_clip_seconds)
        chosen = _pick_window(all_windows, analyses, beat_duration, overlaps_used)
        if chosen is None:
            log.warning("Ran out of fresh footage for beat %r; allowing reuse.", beat.beat)
            chosen = _pick_window(all_windows, analyses, beat_duration, lambda *_: False)
        if chosen is None:
            raise InsufficientFootageError(
                f"Could not find any usable footage window for beat '{beat.beat}'. "
                f"Add more gameplay clips for '{game}'."
            )
        path, start, end, score = chosen
        used_ranges.setdefault(path, []).append((start, end))
        selections[orig_idx] = ClipSelection(
            beat=beat.beat, beat_text=beat.text, file_path=path,
            start=start, end=end, highlight_score=score,
        )

    return [selections[i] for i in range(len(beats))]


def _pick_window(all_windows, analyses: dict[str, FootageAnalysis], beat_duration: float, overlaps_used):
    candidates = list(all_windows)
    random.shuffle(candidates)  # break ties across equally-scored windows for variety across videos
    candidates.sort(key=lambda pw: pw[1].score, reverse=True)

    for path, window in candidates:
        duration = analyses[path].duration
        center = (window.start + window.end) / 2
        start = max(0.0, center - beat_duration / 2)
        end = min(duration, start + beat_duration)
        start = max(0.0, end - beat_duration)
        if end - start < beat_duration * 0.6:
            continue
        if overlaps_used(path, start, end):
            continue
        return path, start, end, window.score
    return None
