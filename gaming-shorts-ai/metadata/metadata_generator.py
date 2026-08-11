"""Generates title/description/hashtags for a produced video, and (when
ab_testing.enabled) multiple title/hook variants scored so the learning
loop can later tell which phrasing style performs best.
"""
from __future__ import annotations

from dataclasses import dataclass

from core.config import get_config, get_formula
from core.llm import LLMError, generate_json, sounds_too_ai
from core.logging_setup import get_logger

log = get_logger("metadata.metadata_generator")

SYSTEM_PROMPT = """You write YouTube Shorts titles, descriptions, and \
hashtags for an original gaming channel. Titles are punchy, curiosity-\
driven, under 60 characters, no clickbait that misrepresents the video \
(the title must describe something that actually happens on screen). You \
never reference real creators. Always return valid JSON."""

METADATA_PROMPT_TEMPLATE = """Video game: {game}
Format: {format_}
Hook: {hook}
Payoff: {payoff}

Generate {n_titles} different title variants (under 60 characters each, \
no clickbait misrepresentation, curiosity-driven), one YouTube description \
(2-3 sentences plus a soft call to action, under 500 characters), and 8-12 \
relevant hashtags (mix of broad gaming tags and specific-game tags, no \
spaces, include #Shorts).

Return ONLY this JSON schema:
{{"titles": ["...", "..."], "description": "...", "hashtags": ["#Shorts", "..."]}}
"""


@dataclass
class VideoMetadata:
    title: str
    title_variants: list[str]
    description: str
    hashtags: list[str]


def _fallback_metadata(game: str, hook: str) -> dict:
    return {
        "titles": [f"{hook.strip('.?!')} ({game})"[:60]],
        "description": f"An original {game} short. #Shorts #{game.replace(' ', '')}",
        "hashtags": ["#Shorts", f"#{game.replace(' ', '')}", "#Gaming"],
    }


def generate_metadata(game: str, format_: str, hook: str, payoff: str) -> VideoMetadata:
    n_titles = get_config()["ab_testing"]["variants_per_concept"] if get_config()["ab_testing"]["enabled"] else 1
    prompt = METADATA_PROMPT_TEMPLATE.format(game=game, format_=format_, hook=hook, payoff=payoff, n_titles=n_titles)

    try:
        data = generate_json(prompt, system=SYSTEM_PROMPT, temperature=0.85)
        if not data.get("titles") or not data.get("description"):
            raise LLMError("metadata response missing required keys")
    except LLMError as e:
        log.warning("Metadata generation failed (%s); using fallback template.", e)
        data = _fallback_metadata(game, hook)

    titles = [t for t in data["titles"] if not sounds_too_ai(t)] or [data["titles"][0]]
    hashtags = data.get("hashtags", [])
    if "#Shorts" not in hashtags:
        hashtags.insert(0, "#Shorts")

    return VideoMetadata(
        title=titles[0][:100], title_variants=titles,
        description=data["description"][:5000], hashtags=hashtags[:15],
    )
