"""Pre-upload quality gate. Runs a battery of automated checks against the
render + the pipeline data that produced it, and produces a QUALITY SCORE
/100. Videos below config.quality_control.min_score_to_upload (or the
per-channel override) never reach publishing/youtube_uploader.py.

Some checks from the original spec ("is there a watermark", "is content
inappropriate") don't have a reliable free/local detector for arbitrary
footage; where that's true, this module runs the closest practical
approximation and says so explicitly in the report rather than silently
skipping or pretending to check something it can't.
"""
from __future__ import annotations

import json
import subprocess
from dataclasses import dataclass, field
from pathlib import Path

from core.config import get_config
from core.logging_setup import get_logger
from editing.captions import CaptionChunk
from gameplay.clip_selector import ClipSelection

log = get_logger("editing.quality_control")

BLOCKLIST_WORDS = {
    # Minimal safety-net keyword check on generated narration. This is not
    # a substitute for reviewing the dashboard's "approve" step -- it only
    # catches egregious LLM missteps before they reach QC.
    "kill yourself", "suicide", "nazi", "slur",
}


@dataclass
class QCIssue:
    check: str
    severity: str   # 'fail' | 'warn'
    message: str


@dataclass
class QualityReport:
    score: float
    passed: bool
    issues: list[QCIssue] = field(default_factory=list)
    breakdown: dict = field(default_factory=dict)


def _ffprobe(path: Path) -> dict:
    cmd = ["ffprobe", "-v", "quiet", "-print_format", "json", "-show_format", "-show_streams", str(path)]
    try:
        proc = subprocess.run(cmd, capture_output=True, timeout=30)
    except FileNotFoundError as e:
        raise RuntimeError("ffprobe not found on PATH -- install ffmpeg (includes ffprobe).") from e
    if proc.returncode != 0:
        raise RuntimeError(f"ffprobe failed on {path}: {proc.stderr.decode(errors='replace')}")
    return json.loads(proc.stdout)


def run_quality_control(render_path: Path, ass_path: Path, clips: list[ClipSelection],
                         caption_chunks: list[CaptionChunk], narration_text: str,
                         min_score_override: float | None = None) -> QualityReport:
    cfg = get_config()
    video_cfg = cfg["video"]
    qc_cfg = cfg["quality_control"]

    issues: list[QCIssue] = []
    breakdown: dict[str, float] = {}
    score = 100.0

    def deduct(check: str, points: float, severity: str, message: str) -> None:
        nonlocal score
        score -= points
        issues.append(QCIssue(check=check, severity=severity, message=message))

    # --- Resolution / aspect ratio -----------------------------------
    try:
        probe = _ffprobe(render_path)
        v_stream = next((s for s in probe["streams"] if s["codec_type"] == "video"), None)
        a_stream = next((s for s in probe["streams"] if s["codec_type"] == "audio"), None)
        duration = float(probe["format"].get("duration", 0))
    except Exception as e:
        deduct("ffprobe", 100, "fail", f"Could not probe render: {e}")
        return QualityReport(score=0, passed=False, issues=issues, breakdown=breakdown)

    if v_stream is None:
        deduct("video_stream", 30, "fail", "No video stream found in render.")
    else:
        w, h = int(v_stream["width"]), int(v_stream["height"])
        min_w, min_h = qc_cfg["min_resolution"]
        breakdown["resolution"] = 100.0 if (w >= min_w and h >= min_h and abs(h / w - 16 / 9) < 0.05) else 0.0
        if w < min_w or h < min_h:
            deduct("resolution", 20, "fail", f"Render is {w}x{h}, below minimum {min_w}x{min_h}.")
        if abs(h / w - 16 / 9) >= 0.05:
            deduct("aspect_ratio", 15, "fail", f"Render aspect ratio {w}:{h} is not 9:16.")

    # --- Duration ------------------------------------------------------
    max_d = video_cfg["max_duration_seconds"]
    min_d = video_cfg["min_duration_seconds"]
    breakdown["duration"] = 100.0 if min_d <= duration <= max_d else 0.0
    if duration > max_d:
        deduct("duration", 15, "fail", f"Render is {duration:.1f}s, exceeds Shorts-safe max {max_d}s.")
    elif duration < min_d:
        deduct("duration", 10, "warn", f"Render is {duration:.1f}s, below target min {min_d}s.")

    # --- Audio presence --------------------------------------------------
    if a_stream is None:
        deduct("audio_present", 20, "fail", "No audio stream found in render.")
    else:
        breakdown["audio_present"] = 100.0

    # --- Captions synchronized / readable ---------------------------------
    if qc_cfg["require_captions"]:
        if not caption_chunks:
            deduct("captions_present", 15, "fail", "No caption chunks were generated.")
        else:
            gaps = []
            for prev, nxt in zip(caption_chunks, caption_chunks[1:]):
                gaps.append(nxt.start - prev.end)
            max_gap = max(gaps) if gaps else 0.0
            breakdown["caption_sync"] = 100.0 if max_gap <= qc_cfg["max_caption_gap_seconds"] else 40.0
            if max_gap > qc_cfg["max_caption_gap_seconds"]:
                deduct("caption_gap", 10, "warn",
                       f"Largest silent gap between captions is {max_gap:.1f}s "
                       f"(>{qc_cfg['max_caption_gap_seconds']}s dead space).")
            first_start = caption_chunks[0].start
            if first_start > 1.5:
                deduct("hook_timing", 10, "warn",
                       f"First caption doesn't appear until {first_start:.1f}s -- hook may be too slow.")

    # --- Visual movement / repetitiveness (from clip selection data) -----
    if clips:
        avg_clip_len = sum(c.end - c.start for c in clips) / len(clips)
        cuts_per_10s = len(clips) / (duration / 10) if duration else 0
        breakdown["visual_pacing"] = min(100.0, cuts_per_10s / qc_cfg["min_scene_changes_per_10s"] * 100)
        if cuts_per_10s < qc_cfg["min_scene_changes_per_10s"]:
            deduct("visual_pacing", 10, "warn",
                   f"Only {cuts_per_10s:.1f} cuts/10s (target >= {qc_cfg['min_scene_changes_per_10s']}); "
                   f"video may feel static.")
        seen_ranges: dict[str, list[tuple[float, float]]] = {}
        dup_count = 0
        for c in clips:
            for s, e in seen_ranges.get(c.file_path, []):
                if abs(s - c.start) < 0.5:
                    dup_count += 1
            seen_ranges.setdefault(c.file_path, []).append((c.start, c.end))
        if dup_count:
            deduct("repetition", 5 * dup_count, "warn",
                   f"{dup_count} beat(s) reused near-identical footage ranges (footage library may be too small).")

    # --- Basic content safety net -----------------------------------------
    lowered = narration_text.lower()
    hit = next((w for w in BLOCKLIST_WORDS if w in lowered), None)
    if hit:
        deduct("content_safety", 100, "fail", f"Narration contains blocked term: '{hit}'.")

    # --- Limitations we're explicit about, not silent about --------------
    issues.append(QCIssue(
        check="watermark_detection", severity="warn",
        message="No automated watermark/logo detector is included (would need a trained "
                "model per possible source). Mitigation: only use gameplay_footage/ you "
                "recorded/licensed yourself -- the pipeline never pulls from unknown sources.",
    ))

    score = max(0.0, min(100.0, score))
    min_required = min_score_override if min_score_override is not None else qc_cfg["min_score_to_upload"]
    passed = score >= min_required and not any(i.severity == "fail" for i in issues)

    return QualityReport(score=round(score, 1), passed=passed, issues=issues, breakdown=breakdown)
