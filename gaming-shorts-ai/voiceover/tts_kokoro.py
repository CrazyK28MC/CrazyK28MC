"""Kokoro-82M TTS (Apache-2.0, ONNX) -- the primary voice engine. Natural,
fast (real-time on CPU), multi-voice, no watermark, commercially usable.

Uses the `kokoro-onnx` package: https://github.com/thewh1teagle/kokoro-onnx
Requires the model + voices files downloaded once (see INSTALL.md):
  kokoro-v1.0.onnx
  voices-v1.0.bin
"""
from __future__ import annotations

from pathlib import Path

import numpy as np
import soundfile as sf

from core.config import env, get_config, resolve_path
from core.logging_setup import get_logger

log = get_logger("voiceover.tts_kokoro")

# A representative subset of Kokoro's bundled voices, by gender/accent --
# pick per-channel in channels.yaml `voice:`.
VOICES = {
    "af_heart": "US female, warm/energetic",
    "af_bella": "US female, bright",
    "am_michael": "US male, confident",
    "am_fenrir": "US male, deep",
    "bf_emma": "UK female",
    "bm_george": "UK male",
}

_engine = None


def _model_paths() -> tuple[Path, Path]:
    model_path = resolve_path(env("KOKORO_MODEL_PATH", "assets/models/kokoro-v1.0.onnx"))
    voices_path = resolve_path(env("KOKORO_VOICES_PATH", "assets/models/voices-v1.0.bin"))
    return model_path, voices_path


def is_available() -> bool:
    model_path, voices_path = _model_paths()
    try:
        import kokoro_onnx  # noqa: F401
    except ImportError:
        return False
    return model_path.exists() and voices_path.exists()


def _get_engine():
    global _engine
    if _engine is None:
        from kokoro_onnx import Kokoro

        model_path, voices_path = _model_paths()
        _engine = Kokoro(str(model_path), str(voices_path))
    return _engine


def synthesize(text: str, out_path: Path, voice: str = "af_heart", speed: float = 1.0) -> Path:
    """Synthesizes `text` to a mono WAV file at out_path. Raises RuntimeError
    if Kokoro isn't installed/downloaded -- callers should catch this and
    fall back to tts_piper.synthesize."""
    if not is_available():
        raise RuntimeError(
            "Kokoro model files not found. Run scripts/download_models.py "
            "or see INSTALL.md to fetch kokoro-v1.0.onnx + voices-v1.0.bin."
        )
    if voice not in VOICES:
        log.warning("Unknown Kokoro voice %r, falling back to af_heart", voice)
        voice = "af_heart"

    engine = _get_engine()
    sample_rate = get_config()["tts"]["sample_rate"]
    samples, sr = engine.create(text, voice=voice, speed=speed, lang="en-us")
    out_path.parent.mkdir(parents=True, exist_ok=True)
    sf.write(str(out_path), np.asarray(samples), sr or sample_rate)
    return out_path
