"""High-level voiceover step: pick an engine (Kokoro, falling back to
Piper), synthesize the full narration, then run faster-whisper over the
(clean, TTS-generated) audio to get word-level timestamps for caption
sync -- this is more reliable than trying to predict timing from text
alone, since actual speaking rate varies per line/engine.
"""
from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

from core.config import get_config
from core.logging_setup import get_logger
from voiceover import tts_kokoro, tts_piper

log = get_logger("voiceover.pipeline")


@dataclass
class WordTiming:
    word: str
    start: float
    end: float


@dataclass
class VoiceoverResult:
    audio_path: Path
    duration_seconds: float
    words: list[WordTiming]
    engine_used: str


def synthesize_narration(text: str, out_path: Path, voice: str, speed: float = 1.0) -> tuple[Path, str]:
    """Tries Kokoro first, falls back to Piper. Raises RuntimeError only if
    neither engine is available -- the pipeline should treat that as a hard
    stop with a clear setup instruction, not silently produce a video with
    no audio."""
    cfg = get_config()["tts"]
    primary, fallback = cfg["engine"], cfg["fallback_engine"]

    engines = {"kokoro": tts_kokoro, "piper": tts_piper}
    order = [primary, fallback] if primary != fallback else [primary]

    last_error = None
    for engine_name in order:
        engine = engines[engine_name]
        try:
            if not engine.is_available():
                log.info("%s not available, trying next engine", engine_name)
                continue
            engine.synthesize(text, out_path, voice=voice, speed=speed)
            return out_path, engine_name
        except Exception as e:  # noqa: BLE001 -- deliberately broad, TTS engines raise all sorts
            log.warning("%s synthesis failed: %s", engine_name, e)
            last_error = e

    raise RuntimeError(
        "No TTS engine is available. Install Kokoro (recommended) or Piper -- "
        "see INSTALL.md 'Voiceover setup'. Last error: " + str(last_error)
    )


def align_words(audio_path: Path) -> list[WordTiming]:
    from faster_whisper import WhisperModel

    stt_cfg = get_config()["stt"]
    model = WhisperModel(
        stt_cfg["model_size"], device=stt_cfg["device"], compute_type=stt_cfg["compute_type"]
    )
    segments, _info = model.transcribe(str(audio_path), word_timestamps=True)
    words: list[WordTiming] = []
    for seg in segments:
        for w in seg.words or []:
            words.append(WordTiming(word=w.word.strip(), start=w.start, end=w.end))
    return words


def get_audio_duration(audio_path: Path) -> float:
    import soundfile as sf

    info = sf.info(str(audio_path))
    return info.frames / info.samplerate


def produce_voiceover(text: str, out_path: Path, voice: str, speed: float = 1.0) -> VoiceoverResult:
    path, engine_used = synthesize_narration(text, out_path, voice=voice, speed=speed)
    duration = get_audio_duration(path)
    try:
        words = align_words(path)
    except Exception as e:
        log.warning("Word-level alignment failed (%s); captions will use "
                    "even-split timing instead of Whisper timestamps.", e)
        words = _even_split_fallback(text, duration)
    return VoiceoverResult(audio_path=path, duration_seconds=duration, words=words, engine_used=engine_used)


def _even_split_fallback(text: str, duration: float) -> list[WordTiming]:
    words = text.split()
    if not words:
        return []
    per_word = duration / len(words)
    return [
        WordTiming(word=w, start=i * per_word, end=(i + 1) * per_word)
        for i, w in enumerate(words)
    ]
