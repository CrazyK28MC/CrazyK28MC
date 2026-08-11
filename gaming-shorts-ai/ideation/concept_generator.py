"""LLM-driven original concept generation. Every concept is forced into the
HOOK -> SETUP -> ESCALATION -> SURPRISE -> PAYOFF shape from formula.yaml,
grounded in the real trend signals gathered for that game (so ideas stay
tied to something actually happening, not generic tropes).
"""
from __future__ import annotations

import random

from core.config import get_formula
from core.llm import LLMError, generate_json, sounds_too_ai
from core.logging_setup import get_logger

log = get_logger("ideation.concept_generator")

SYSTEM_PROMPT = """You write short-form gaming video concepts for an original \
YouTube Shorts channel. You have never seen and must never reference any \
specific existing creator, channel, or video. You write in casual internet/\
gaming language a teenager would actually use out loud -- contractions, \
short punchy sentences, no corporate phrasing, no "as an AI" caveats, no \
greetings, no channel intros. You always return valid JSON matching the \
requested schema exactly."""

CONCEPT_PROMPT_TEMPLATE = """Generate {n} ORIGINAL YouTube Shorts video concepts about {game}.

Format/angle to use: {format_name} ({format_hint})

Real signals from this week (use these as inspiration for what's currently \
relevant, do NOT copy any title verbatim):
{signal_summary}

Each concept MUST follow this exact 5-beat structure:
- hook: one sentence, said in the first 1-2 seconds, a claim/question/anomaly. \
Never a greeting. Never "in this video". Under 15 words.
- setup: 1-2 sentences showing the strange/at-stake thing.
- escalation: 2-4 short "and then" beats (as a single string, beats separated \
by " | "), each stranger than the last.
- surprise: one sentence that subverts what setup implied.
- payoff: one sentence that concretely resolves the open loop.

Return ONLY this JSON schema:
{{"concepts": [{{"title_concept": "...", "hook": "...", "setup": "...", \
"escalation": "...", "surprise": "...", "payoff": "..."}}]}}
"""

FORMAT_HINTS = {
    "mystery": "an unexplained thing the player investigates",
    "hidden_secret": "an undiscovered room/item/mechanic found in the game",
    "myth_test": "testing whether a community rumor about the game is true",
    "survival_challenge": "a self-imposed challenge with escalating difficulty",
    "update_reaction": "reacting to/exploring something new an update added",
    "weird_glitch": "an unexpected bug or unintended interaction",
    "rare_event": "an extremely low-probability in-game event happening",
}


def _summarize_signals(signals: dict) -> str:
    lines = []
    for yt in signals.get("youtube", [])[:4]:
        titles = ", ".join(yt.get("sample_titles", [])[:3])
        if titles:
            lines.append(f"- YouTube activity around: {titles}")
    for rd in signals.get("reddit", [])[:2]:
        posts = ", ".join(p["title"] for p in rd.get("top_posts", [])[:3])
        if posts:
            lines.append(f"- Reddit r/{rd['subreddit']} discussing: {posts}")
    if not lines:
        lines.append("- (no strong live signal this run; generate from general knowledge of the game)")
    return "\n".join(lines)


def generate_concepts(game: str, signals: dict, n: int = 4, format_override: str | None = None) -> list[dict]:
    formats = signals.get("formats") or ["mystery"]
    format_name = format_override or random.choice(formats)
    hint = FORMAT_HINTS.get(format_name, "an interesting in-game moment")

    prompt = CONCEPT_PROMPT_TEMPLATE.format(
        n=n, game=game, format_name=format_name, format_hint=hint,
        signal_summary=_summarize_signals(signals),
    )

    try:
        data = generate_json(prompt, system=SYSTEM_PROMPT, temperature=0.9)
    except LLMError as e:
        log.error("Concept generation failed for %s: %s", game, e)
        return []

    concepts = data.get("concepts", [])
    cleaned = []
    for c in concepts:
        required = {"title_concept", "hook", "setup", "escalation", "surprise", "payoff"}
        if not required.issubset(c.keys()):
            continue
        flags = sounds_too_ai(c["hook"]) + sounds_too_ai(c["setup"])
        if flags:
            log.info("Dropping concept with banned phrasing %s: %r", flags, c["hook"])
            continue
        c["game"] = game
        c["format"] = format_name
        cleaned.append(c)
    return cleaned
