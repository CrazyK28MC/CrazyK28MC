"""FFmpeg filtergraph fragment builders for the visual effects layer: 9:16
crop, Ken-Burns zoom, punch-in on beat starts, screen shake on CV highlight
spikes, and blur for transitions. Each function returns a filter *fragment*
string (no leading/trailing semicolon) that editing/assembler.py wires into
a full `-filter_complex` graph with explicit labels.

These are deliberately conservative (small zoom ranges, short shakes) per
the brief's "avoid over-editing" requirement -- the result should read as a
professionally edited Short, not a slideshow with effects on everything.
"""
from __future__ import annotations

from dataclasses import dataclass

from core.config import get_config


def crop_to_vertical(in_label: str, out_label: str, focus_x_pct: float = 0.5) -> str:
    """Crops/pads source footage to the target 9:16 canvas. `focus_x_pct`
    (0-1) lets the clip selector bias which horizontal slice of wide
    gameplay footage stays in frame (e.g. keep a chat-heavy left HUD out of
    frame) -- default 0.5 is a dead-center crop."""
    cfg = get_config()["video"]
    w, h = cfg["width"], cfg["height"]
    focus_x_pct = min(max(focus_x_pct, 0.0), 1.0)
    return (
        f"[{in_label}]scale=-2:{h}:force_original_aspect_ratio=increase,"
        f"crop={w}:{h}:'min(max(0,(in_w-{w})*{focus_x_pct}),in_w-{w})':0"
        f"[{out_label}]"
    )


def ken_burns_zoom(in_label: str, out_label: str, duration: float, fps: int,
                    zoom_from: float = 1.0, zoom_to: float = 1.07) -> str:
    """Slow, continuous zoom across the whole clip -- the "constant subtle
    motion" layer that keeps static-camera gameplay from looking like a
    still frame. Uses zoompan, which evaluates per output frame."""
    n_frames = max(int(duration * fps), 1)
    w, h = get_config()["video"]["width"], get_config()["video"]["height"]
    zoom_expr = f"'{zoom_from}+({zoom_to}-{zoom_from})*on/{n_frames}'"
    return (
        f"[{in_label}]zoompan=z={zoom_expr}:d=1:s={w}x{h}:fps={fps}"
        f"[{out_label}]"
    )


def punch_in(in_label: str, out_label: str, duration: float, fps: int,
             punch_seconds: float = 0.25, punch_scale: float = 1.12) -> str:
    """Fast scale-up-then-settle at the very start of a clip -- used on
    escalation/surprise beat cuts for a "gotcha" punch, per formula.yaml's
    zoom_on_beat_boundary rule. Implemented as a zoompan ease-out over the
    first `punch_seconds`, holding at 1.0 for the remainder."""
    n_frames = max(int(duration * fps), 1)
    punch_frames = max(int(punch_seconds * fps), 1)
    w, h = get_config()["video"]["width"], get_config()["video"]["height"]
    zoom_expr = (
        f"'if(lte(on,{punch_frames}),"
        f"{punch_scale}-({punch_scale}-1.0)*on/{punch_frames},1.0)'"
    )
    return f"[{in_label}]zoompan=z={zoom_expr}:d=1:s={w}x{h}:fps={fps}[{out_label}]"


def screen_shake(in_label: str, out_label: str, duration: float, fps: int,
                  intensity_px: int = 10) -> str:
    """Short oscillating crop offset -- reserved for beats whose CV
    highlight_score exceeds formula.yaml's shake_on_cv_highlight_score_above
    threshold, so it reads as "something big just happened" rather than a
    tic applied everywhere."""
    cfg = get_config()["video"]
    w, h = cfg["width"], cfg["height"]
    return (
        f"[{in_label}]scale={w + intensity_px * 4}:{h + intensity_px * 4},"
        f"crop={w}:{h}:"
        f"'({intensity_px*2})+{intensity_px}*sin(2*PI*8*t)':"
        f"'({intensity_px*2})+{intensity_px}*cos(2*PI*8*t)'"
        f"[{out_label}]"
    )


def gaussian_blur(in_label: str, out_label: str, sigma: float = 12.0) -> str:
    return f"[{in_label}]gblur=sigma={sigma}[{out_label}]"


def crossfade_transition(in_a: str, in_b: str, out_label: str, duration: float, offset: float) -> str:
    """xfade between two consecutive clips -- used sparingly (hook->setup
    and surprise->payoff only; see assembler.py) so most cuts stay hard/fast
    per the "new stimulus every 1-3s" pacing rule, and only the two beats
    that benefit from a smoothed transition get one."""
    return f"[{in_a}][{in_b}]xfade=transition=fade:duration={duration}:offset={offset}[{out_label}]"


@dataclass
class ClipEffectPlan:
    zoom: bool = True
    punch_in: bool = False
    shake: bool = False
    blur_in: bool = False


def plan_for_beat(beat_name: str, highlight_score: float, shake_threshold: float) -> ClipEffectPlan:
    return ClipEffectPlan(
        zoom=True,
        punch_in=beat_name in ("escalation", "surprise"),
        shake=highlight_score >= shake_threshold,
        blur_in=beat_name == "surprise",
    )
