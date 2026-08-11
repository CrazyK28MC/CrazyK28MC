"""The FFmpeg-driven assembly stage: takes clip selections + voiceover +
sound plan + ASS captions and renders the final 9:16 mp4.

Builds one explicit `-filter_complex` graph (logged in full on every run,
saved next to the render, so a bad render is debuggable from the log alone
instead of needing to reproduce it interactively).
"""
from __future__ import annotations

import subprocess
from dataclasses import dataclass, field
from pathlib import Path

from core.config import get_config, get_formula, resolve_path
from core.logging_setup import get_logger
from editing import effects
from editing.sound_design import SoundEvent
from gameplay.clip_selector import ClipSelection
from voiceover.voiceover_pipeline import VoiceoverResult

log = get_logger("editing.assembler")


class RenderError(RuntimeError):
    pass


@dataclass
class TimedBeat:
    beat: str
    start: float
    end: float


class FFmpegGraphBuilder:
    def __init__(self):
        self.inputs: list[list[str]] = []   # each entry is the -ss/-t/-i args for one input
        self.filters: list[str] = []
        self._label_counter = 0

    def add_input(self, path: str, ss: float | None = None, t: float | None = None) -> int:
        args = []
        if ss is not None:
            args += ["-ss", f"{ss:.3f}"]
        if t is not None:
            args += ["-t", f"{t:.3f}"]
        args += ["-i", path]
        self.inputs.append(args)
        return len(self.inputs) - 1

    def new_label(self, prefix: str) -> str:
        self._label_counter += 1
        return f"{prefix}{self._label_counter}"

    def add_filter(self, fragment: str) -> None:
        self.filters.append(fragment)

    def build_input_args(self) -> list[str]:
        out = []
        for args in self.inputs:
            out += args
        return out

    def build_filter_complex(self) -> str:
        return ";".join(self.filters)


def resolve_timeline(clips: list[ClipSelection]) -> list[TimedBeat]:
    timeline = []
    t = 0.0
    for c in clips:
        dur = c.end - c.start
        timeline.append(TimedBeat(beat=c.beat, start=t, end=t + dur))
        t += dur
    return timeline


def _build_video_chain(builder: FFmpegGraphBuilder, clips: list[ClipSelection],
                        shake_threshold: float, fps: int) -> str:
    processed_labels = []
    for i, clip in enumerate(clips):
        input_idx = builder.add_input(clip.file_path, ss=clip.start, t=clip.end - clip.start)
        duration = clip.end - clip.start
        plan = effects.plan_for_beat(clip.beat, clip.highlight_score, shake_threshold)

        cur = f"{input_idx}:v"
        cropped = builder.new_label("crop")
        builder.add_filter(effects.crop_to_vertical(cur, cropped))
        cur = cropped

        if plan.punch_in:
            zoomed = builder.new_label("punch")
            builder.add_filter(effects.punch_in(cur, zoomed, duration, fps))
            cur = zoomed
        elif plan.zoom:
            zoomed = builder.new_label("zoom")
            builder.add_filter(effects.ken_burns_zoom(cur, zoomed, duration, fps))
            cur = zoomed

        if plan.shake:
            shaken = builder.new_label("shake")
            builder.add_filter(effects.screen_shake(cur, shaken, duration, fps))
            cur = shaken

        norm = builder.new_label("norm")
        builder.add_filter(f"[{cur}]fps={fps},setsar=1[{norm}]")
        processed_labels.append(norm)

    concat_inputs = "".join(f"[{lbl}]" for lbl in processed_labels)
    concat_out = builder.new_label("vconcat")
    builder.add_filter(f"{concat_inputs}concat=n={len(processed_labels)}:v=1:a=0[{concat_out}]")
    return concat_out


def _build_audio_chain(builder: FFmpegGraphBuilder, voiceover_path: Path,
                        sound_events: list[SoundEvent], total_duration: float) -> str:
    vo_idx = builder.add_input(str(voiceover_path))
    narration_label = f"{vo_idx}:a"
    norm_narration = builder.new_label("narr")
    builder.add_filter(f"[{narration_label}]volume=1.0[{norm_narration}]")

    mix_labels = [norm_narration]
    for event in sound_events:
        idx = builder.add_input(str(event.file))
        delayed = builder.new_label("adel")
        delay_ms = max(int(event.start * 1000), 0)
        builder.add_filter(
            f"[{idx}:a]volume={event.volume},adelay={delay_ms}|{delay_ms},apad[{delayed}]"
        )
        mix_labels.append(delayed)

    mix_inputs = "".join(f"[{lbl}]" for lbl in mix_labels)
    mixed = builder.new_label("amix")
    builder.add_filter(
        f"{mix_inputs}amix=inputs={len(mix_labels)}:duration=first:dropout_transition=0,"
        f"loudnorm=I=-14:TP=-1.5:LRA=11[{mixed}]"
    )
    return mixed


def assemble_video(clips: list[ClipSelection], voiceover: VoiceoverResult,
                    sound_events: list[SoundEvent], ass_path: Path, out_path: Path,
                    dry_run: bool = False) -> tuple[Path, list[str]]:
    cfg = get_config()["video"]
    formula = get_formula()
    fps = cfg["fps"]

    builder = FFmpegGraphBuilder()
    video_out = _build_video_chain(
        builder, clips, formula["pacing"]["shake_on_cv_highlight_score_above"], fps
    )
    # Burn in captions as the very last video-graph step.
    captioned = builder.new_label("captioned")
    ass_path_escaped = str(ass_path).replace("\\", "/").replace(":", r"\:")
    builder.add_filter(f"[{video_out}]ass='{ass_path_escaped}'[{captioned}]")

    total_duration = sum(c.end - c.start for c in clips)
    audio_out = _build_audio_chain(builder, voiceover.audio_path, sound_events, total_duration)

    out_path.parent.mkdir(parents=True, exist_ok=True)
    cmd = ["ffmpeg", "-y", *builder.build_input_args(),
           "-filter_complex", builder.build_filter_complex(),
           "-map", f"[{captioned}]", "-map", f"[{audio_out}]",
           "-r", str(fps), "-c:v", "libx264", "-pix_fmt", "yuv420p",
           "-b:v", cfg["video_bitrate"], "-c:a", "aac", "-b:a", cfg["audio_bitrate"],
           "-shortest", str(out_path)]

    log_path = out_path.with_suffix(".ffmpeg_command.log")
    log_path.write_text(" \\\n  ".join(cmd), encoding="utf-8")
    log.info("FFmpeg command logged to %s", log_path)

    if dry_run:
        return out_path, cmd

    try:
        proc = subprocess.run(cmd, capture_output=True, timeout=600)
    except FileNotFoundError as e:
        raise RenderError(
            "ffmpeg was not found on PATH. Install it -- see INSTALL.md."
        ) from e
    if proc.returncode != 0:
        stderr_tail = proc.stderr.decode(errors="replace")[-4000:]
        (out_path.with_suffix(".ffmpeg_error.log")).write_text(stderr_tail, encoding="utf-8")
        raise RenderError(f"FFmpeg render failed (see {out_path.with_suffix('.ffmpeg_error.log')}): "
                           f"{stderr_tail[-800:]}")
    return out_path, cmd
