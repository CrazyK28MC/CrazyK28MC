"""Thin wrapper around a local Ollama server. No cloud LLM dependency.

Ollama exposes a REST API at http://localhost:11434 once you've run
`ollama pull llama3.1:8b-instruct-q4_K_M` (see INSTALL.md). This wrapper
adds: JSON-mode parsing with repair-retry, deterministic seeding for
reproducible A/B variants, and a simple "sounds like AI" post-filter.
"""
from __future__ import annotations

import json
import re
from typing import Any, Optional

import requests

from core.config import get_config
from core.logging_setup import get_logger

log = get_logger("llm")

# Phrases that make generated scripts read as obviously AI-written or as
# the kind of channel-intro fluff the formula explicitly forbids.
BANNED_PHRASES = [
    "hey guys", "hey everyone", "welcome back", "in this video",
    "as an ai", "i'm an ai", "let's dive in", "without further ado",
    "in today's video", "make sure to subscribe", "smash that like button",
]


class LLMError(RuntimeError):
    pass


def _base_url() -> str:
    return get_config()["llm"]["base_url"].rstrip("/")


def is_available() -> bool:
    try:
        r = requests.get(f"{_base_url()}/api/tags", timeout=5)
        return r.ok
    except requests.RequestException:
        return False


def generate(prompt: str, system: Optional[str] = None, json_mode: bool = False,
             temperature: Optional[float] = None, seed: Optional[int] = None) -> str:
    """Call Ollama's /api/generate (non-chat, simplest + most predictable)."""
    cfg = get_config()["llm"]
    payload: dict[str, Any] = {
        "model": cfg["model"],
        "prompt": prompt,
        "stream": False,
        "options": {
            "temperature": temperature if temperature is not None else cfg["temperature"],
        },
    }
    if system:
        payload["system"] = system
    if json_mode:
        payload["format"] = "json"
    if seed is not None:
        payload["options"]["seed"] = seed

    try:
        r = requests.post(
            f"{_base_url()}/api/generate", json=payload, timeout=cfg["timeout_seconds"]
        )
        r.raise_for_status()
    except requests.RequestException as e:
        raise LLMError(
            f"Could not reach Ollama at {_base_url()}. Is `ollama serve` running "
            f"and has `ollama pull {cfg['model']}` completed? Original error: {e}"
        ) from e

    data = r.json()
    return data.get("response", "")


def generate_json(prompt: str, system: Optional[str] = None,
                   temperature: Optional[float] = None, seed: Optional[int] = None,
                   max_repair_attempts: int = 2) -> dict:
    """Generate and parse JSON, retrying with a repair prompt on failure."""
    text = generate(prompt, system=system, json_mode=True, temperature=temperature, seed=seed)
    for attempt in range(max_repair_attempts + 1):
        parsed = _try_parse_json(text)
        if parsed is not None:
            return parsed
        log.warning("LLM returned invalid JSON (attempt %d), asking it to repair", attempt)
        repair_prompt = (
            "The following text was supposed to be valid JSON but failed to parse. "
            "Return ONLY corrected valid JSON, no commentary:\n\n" + text
        )
        text = generate(repair_prompt, json_mode=True, temperature=0.2)
    raise LLMError(f"LLM failed to produce valid JSON after retries. Last output: {text[:500]}")


def _try_parse_json(text: str) -> Optional[dict]:
    text = text.strip()
    match = re.search(r"\{.*\}", text, re.DOTALL)
    candidate = match.group(0) if match else text
    try:
        return json.loads(candidate)
    except json.JSONDecodeError:
        return None


def sounds_too_ai(text: str) -> list[str]:
    """Returns list of banned/red-flag phrases found, empty if clean."""
    lowered = text.lower()
    return [p for p in BANNED_PHRASES if p in lowered]
