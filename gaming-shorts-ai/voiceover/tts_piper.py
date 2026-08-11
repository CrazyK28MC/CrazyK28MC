"""Piper TTS -- zero-GPU, sub-1GB fallback engine. Used automatically when
Kokoro's model files aren't downloaded yet, or Kokoro raises at runtime.
Requires `piper-tts` package + a downloaded .onnx voice model, e.g.
en_US-amy-medium.onnx (see INSTALL.md).
"""
from __future__ import annotations

import subprocess
from pathlib import Path

from core.config import env, resolve_path
from core.logging_setup import get_logger

log = get_logger("voiceover.tts_piper")

VOICES = {
    "en_US-amy-medium": "US female",
    "en_US-danny-low": "US male, young",
    "en_US-ryan-high": "US male",
}


def _voice_model_path(voice: str) -> Path:
    models_dir = resolve_path(env("PIPER_MODELS_DIR", "assets/models/piper"))
    return models_dir / f"{voice}.onnx"


def is_available(voice: str = "en_US-amy-medium") -> bool:
    try:
        import piper  # noqa: F401
    except ImportError:
        return False
    return _voice_model_path(voice).exists()


def synthesize(text: str, out_path: Path, voice: str = "en_US-amy-medium", speed: float = 1.0) -> Path:
    model_path = _voice_model_path(voice)
    if not model_path.exists():
        raise RuntimeError(
            f"Piper voice model not found at {model_path}. Download it via "
            f"scripts/download_models.py or see INSTALL.md."
        )
    out_path.parent.mkdir(parents=True, exist_ok=True)
    length_scale = 1.0 / max(speed, 0.1)  # piper's length_scale is inverse of speed

    cmd = [
        "piper", "--model", str(model_path), "--output_file", str(out_path),
        "--length_scale", str(length_scale),
    ]
    try:
        proc = subprocess.run(cmd, input=text.encode("utf-8"), capture_output=True, timeout=60)
    except FileNotFoundError as e:
        raise RuntimeError(
            "The `piper` CLI was not found on PATH. `pip install piper-tts` "
            "installs it; see INSTALL.md."
        ) from e
    if proc.returncode != 0:
        raise RuntimeError(f"Piper synthesis failed: {proc.stderr.decode(errors='replace')}")
    return out_path
