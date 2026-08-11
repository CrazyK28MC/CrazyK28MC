"""Computer-vision + audio highlight detection over raw gameplay footage.

Cheap, CPU-only, model-free heuristics -- no object detector is bundled
(that would need per-game training data this project can't assume you
have). Instead it ranks *moments* by how much visually/aurally changed,
which correlates well with deaths/explosions/wins/rare-events/reactions in
practice, and is combined with any hints in the filename (e.g.
`boss_fight_01.mp4` boosts that clip's prior).

Signals combined per 1-second window:
  - motion_energy: mean abs frame difference (fast movement, big animations)
  - scene_cut: HSV histogram difference between consecutive sampled frames
     (cuts, flashes, explosions, UI takeovers)
  - audio_energy_spike: RMS energy relative to a rolling baseline (impacts,
     stingers, player reactions/shouting)
"""
from __future__ import annotations

import json
from dataclasses import dataclass, field
from pathlib import Path

import numpy as np

from core.config import resolve_path
from core.logging_setup import get_logger
from gameplay.footage_library import FootageFile, load_cache, save_cache, needs_analysis

log = get_logger("gameplay.cv_analyzer")

SAMPLE_FPS = 4          # frames/sec analyzed, not the render fps
WINDOW_SECONDS = 1.0

FILENAME_KEYWORD_BOOST = {
    "boss": 0.25, "death": 0.2, "win": 0.2, "explosion": 0.25, "rare": 0.3,
    "glitch": 0.2, "secret": 0.25, "fail": 0.15, "clutch": 0.2, "epic": 0.15,
}


@dataclass
class HighlightWindow:
    start: float
    end: float
    motion: float
    scene_cut: float
    audio_energy: float
    score: float


@dataclass
class FootageAnalysis:
    path: str
    game: str
    duration: float
    windows: list[HighlightWindow] = field(default_factory=list)

    def top_windows(self, n: int = 10, min_gap: float = 2.0) -> list[HighlightWindow]:
        ranked = sorted(self.windows, key=lambda w: w.score, reverse=True)
        picked: list[HighlightWindow] = []
        for w in ranked:
            if all(abs(w.start - p.start) >= min_gap for p in picked):
                picked.append(w)
            if len(picked) >= n:
                break
        return picked


def _filename_prior(path: Path) -> float:
    name = path.stem.lower()
    return sum(v for k, v in FILENAME_KEYWORD_BOOST.items() if k in name)


def _analyze_video_cv(path: Path) -> tuple[list[float], list[float], float]:
    """Returns (motion_scores, scene_cut_scores, duration) sampled at
    SAMPLE_FPS, one score per sampled frame transition."""
    import cv2

    cap = cv2.VideoCapture(str(path))
    if not cap.isOpened():
        raise RuntimeError(f"OpenCV could not open {path}")
    native_fps = cap.get(cv2.CAP_PROP_FPS) or 30
    frame_count = cap.get(cv2.CAP_PROP_FRAME_COUNT) or 0
    duration = frame_count / native_fps if native_fps else 0
    step = max(int(round(native_fps / SAMPLE_FPS)), 1)

    motion_scores: list[float] = []
    scene_cut_scores: list[float] = []
    prev_gray = None
    prev_hist = None
    idx = 0
    while True:
        ok = cap.grab()
        if not ok:
            break
        if idx % step == 0:
            ok, frame = cap.retrieve()
            if not ok:
                break
            small = cv2.resize(frame, (160, 284))
            gray = cv2.cvtColor(small, cv2.COLOR_BGR2GRAY)
            hsv = cv2.cvtColor(small, cv2.COLOR_BGR2HSV)
            hist = cv2.calcHist([hsv], [0, 1], None, [16, 16], [0, 180, 0, 256])
            cv2.normalize(hist, hist)

            if prev_gray is not None:
                motion_scores.append(float(np.mean(cv2.absdiff(gray, prev_gray))))
                scene_cut_scores.append(float(cv2.compareHist(hist, prev_hist, cv2.HISTCMP_BHATTACHARYYA)))
            else:
                motion_scores.append(0.0)
                scene_cut_scores.append(0.0)
            prev_gray, prev_hist = gray, hist
        idx += 1
    cap.release()
    return motion_scores, scene_cut_scores, duration


def _analyze_audio_energy(path: Path, duration: float) -> list[float]:
    """Per-WINDOW_SECONDS RMS energy z-score vs the clip's own baseline.
    Falls back to all-zeros if the file has no readable audio track."""
    try:
        import librosa

        y, sr = librosa.load(str(path), sr=16000, mono=True)
        hop = int(sr * WINDOW_SECONDS)
        n_windows = max(int(duration / WINDOW_SECONDS), 1)
        energies = []
        for i in range(n_windows):
            chunk = y[i * hop:(i + 1) * hop]
            if len(chunk) == 0:
                energies.append(0.0)
                continue
            energies.append(float(np.sqrt(np.mean(chunk ** 2))))
        if not energies:
            return [0.0] * n_windows
        mean, std = float(np.mean(energies)), float(np.std(energies)) or 1.0
        return [max(0.0, (e - mean) / std) for e in energies]
    except Exception as e:
        log.info("Audio energy analysis skipped for %s: %s", path.name, e)
        return []


def analyze_file(file: FootageFile) -> FootageAnalysis:
    log.info("Analyzing gameplay footage: %s", file.path)
    motion_scores, scene_cut_scores, duration = _analyze_video_cv(file.path)
    audio_energy = _analyze_audio_energy(file.path, duration)
    filename_prior = _filename_prior(file.path)

    n_windows = max(int(duration / WINDOW_SECONDS), 1)
    windows: list[HighlightWindow] = []
    frames_per_window = max(int(SAMPLE_FPS * WINDOW_SECONDS), 1)

    for w in range(n_windows):
        f_start, f_end = w * frames_per_window, (w + 1) * frames_per_window
        motion = float(np.mean(motion_scores[f_start:f_end])) if motion_scores[f_start:f_end] else 0.0
        cut = float(np.max(scene_cut_scores[f_start:f_end])) if scene_cut_scores[f_start:f_end] else 0.0
        audio = audio_energy[w] if w < len(audio_energy) else 0.0

        norm_motion = min(motion / 40.0, 1.0)
        norm_cut = min(cut * 3.0, 1.0)
        norm_audio = min(max(audio, 0) / 3.0, 1.0)

        score = 0.4 * norm_motion + 0.3 * norm_cut + 0.3 * norm_audio + filename_prior
        windows.append(HighlightWindow(
            start=w * WINDOW_SECONDS, end=(w + 1) * WINDOW_SECONDS,
            motion=norm_motion, scene_cut=norm_cut, audio_energy=norm_audio,
            score=min(score, 1.0),
        ))

    return FootageAnalysis(path=str(file.path), game=file.game, duration=duration, windows=windows)


def analyze_footage(files: list[FootageFile], force: bool = False) -> dict[str, FootageAnalysis]:
    cache = load_cache()
    results: dict[str, FootageAnalysis] = {}
    for file in files:
        key = str(file.path)
        if not force and not needs_analysis(file, cache):
            entry = cache[key]
            windows = [HighlightWindow(**w) for w in entry["windows"]]
            results[key] = FootageAnalysis(path=key, game=entry["game"], duration=entry["duration"], windows=windows)
            continue
        try:
            analysis = analyze_file(file)
        except Exception as e:
            log.error("Failed to analyze %s: %s", file.path, e)
            continue
        results[key] = analysis
        cache[key] = {
            "file_hash": file.file_hash, "game": analysis.game, "duration": analysis.duration,
            "windows": [w.__dict__ for w in analysis.windows],
        }
    save_cache(cache)
    return results
