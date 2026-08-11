"""Builds a sound-design plan: which music track underlies the whole video,
and which SFX fire at which beat transitions. Only ever selects files that
already exist in assets/music/<mood>/ and assets/sfx/ -- this module never
downloads or streams audio, so copyright exposure is limited to whatever
you've deliberately put in those folders (see assets/README.md for a few
CC0/royalty-free source recommendations).
"""
from __future__ import annotations

import random
from dataclasses import dataclass
from pathlib import Path

from core.config import get_config, resolve_path
from core.logging_setup import get_logger

log = get_logger("editing.sound_design")

# Which beat maps to which SFX category (files expected at
# assets/sfx/<category>_*.wav|mp3 -- any filename with that prefix is used).
BEAT_SFX_CATEGORY = {
    "hook": "whoosh",
    "setup": "click",
    "escalation": "whoosh",
    "surprise": "impact",
    "payoff": "pop",
}

FORMAT_MOOD = {
    "mystery": "mysterious",
    "hidden_secret": "mysterious",
    "myth_test": "suspenseful",
    "survival_challenge": "exciting",
    "update_reaction": "exciting",
    "weird_glitch": "chaotic",
    "rare_event": "exciting",
}

MUSIC_VOLUME_UNDER_NARRATION = 0.18
MUSIC_VOLUME_NO_NARRATION = 0.5
SFX_VOLUME = 0.7


@dataclass
class SoundEvent:
    kind: str          # 'music' | 'sfx'
    file: Path
    start: float
    volume: float


def _music_root() -> Path:
    return resolve_path(get_config()["paths"]["music_root"])


def _sfx_root() -> Path:
    return resolve_path(get_config()["paths"]["sfx_root"])


def pick_music(mood: str) -> Path | None:
    mood_dir = _music_root() / mood
    if not mood_dir.exists():
        log.warning("No music folder for mood '%s' (%s) -- rendering without music. "
                    "See assets/README.md to add royalty-free tracks.", mood, mood_dir)
        return None
    candidates = [f for f in mood_dir.iterdir() if f.suffix.lower() in {".mp3", ".wav", ".m4a"}]
    if not candidates:
        log.warning("Music folder %s is empty.", mood_dir)
        return None
    return random.choice(candidates)


def pick_sfx(category: str) -> Path | None:
    sfx_dir = _sfx_root()
    if not sfx_dir.exists():
        return None
    candidates = [
        f for f in sfx_dir.iterdir()
        if f.stem.lower().startswith(category) and f.suffix.lower() in {".mp3", ".wav"}
    ]
    if not candidates:
        return None
    return random.choice(candidates)


def build_sound_plan(format_: str, beats: list, has_narration: bool = True) -> list[SoundEvent]:
    """`beats` is a list of scripting.script_generator.ScriptBeat with
    absolute start/end seconds already resolved (see editing/assembler.py)."""
    events: list[SoundEvent] = []

    mood = FORMAT_MOOD.get(format_, "exciting")
    music_file = pick_music(mood)
    if music_file:
        vol = MUSIC_VOLUME_UNDER_NARRATION if has_narration else MUSIC_VOLUME_NO_NARRATION
        events.append(SoundEvent(kind="music", file=music_file, start=0.0, volume=vol))

    for beat in beats:
        category = BEAT_SFX_CATEGORY.get(beat.beat, "whoosh")
        sfx_file = pick_sfx(category)
        if sfx_file:
            events.append(SoundEvent(kind="sfx", file=sfx_file, start=beat.start, volume=SFX_VOLUME))

    return events
