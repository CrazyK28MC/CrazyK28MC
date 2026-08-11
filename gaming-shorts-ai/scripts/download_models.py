#!/usr/bin/env python3
"""Downloads the local model weights this project needs: Kokoro TTS (ONNX)
and faster-whisper's model (faster-whisper downloads itself on first use via
huggingface_hub, so it isn't fetched here). Piper voices are also fetched
here since they're tiny.

Run once after `pip install -r requirements.txt`:
  python scripts/download_models.py
"""
from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import requests

from core.config import resolve_path

KOKORO_MODEL_URL = "https://github.com/thewh1teagle/kokoro-onnx/releases/download/model-files-v1.0/kokoro-v1.0.onnx"
KOKORO_VOICES_URL = "https://github.com/thewh1teagle/kokoro-onnx/releases/download/model-files-v1.0/voices-v1.0.bin"

PIPER_VOICE_BASE = "https://huggingface.co/rhasspy/piper-voices/resolve/main/en/en_US/amy/medium/en_US-amy-medium"
PIPER_FILES = [f"{PIPER_VOICE_BASE}.onnx", f"{PIPER_VOICE_BASE}.onnx.json"]


def _download(url: str, out_path: Path) -> None:
    if out_path.exists():
        print(f"  already have {out_path.name}, skipping")
        return
    print(f"  downloading {url} -> {out_path}")
    out_path.parent.mkdir(parents=True, exist_ok=True)
    with requests.get(url, stream=True, timeout=120) as r:
        r.raise_for_status()
        with open(out_path, "wb") as f:
            for chunk in r.iter_content(chunk_size=1 << 20):
                f.write(chunk)


def main() -> None:
    models_dir = resolve_path("assets/models")

    print("Kokoro TTS (primary voice engine)...")
    try:
        _download(KOKORO_MODEL_URL, models_dir / "kokoro-v1.0.onnx")
        _download(KOKORO_VOICES_URL, models_dir / "voices-v1.0.bin")
    except Exception as e:
        print(f"  Kokoro download failed ({e}). This is OK -- Piper will be used as fallback. "
              f"Retry later or download manually, see INSTALL.md.")

    print("\nPiper TTS (fallback voice engine)...")
    piper_dir = models_dir / "piper"
    try:
        for url in PIPER_FILES:
            _download(url, piper_dir / Path(url).name)
    except Exception as e:
        print(f"  Piper download failed ({e}). See INSTALL.md to fetch manually.")

    print("\nfaster-whisper models download automatically on first transcription "
          "(cached under ~/.cache/huggingface) -- nothing to do here.")

    print("\nDone.")


if __name__ == "__main__":
    main()
