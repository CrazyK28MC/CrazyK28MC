"""Turns (topic signals + a generated concept) into a 0-100 viral score.

Score = weighted blend of:
  popularity        -- normalized recent view/engagement volume
  growth_rate        -- signals trending up, not just already-saturated
  search_demand       -- YouTube search result density + Reddit discussion volume
  novelty          -- penalizes concepts that look like generic/overused phrasing
  hook_potential      -- heuristic textual analysis of the generated hook line
  surprise_potential    -- heuristic textual analysis of the generated surprise beat
  competition_penalty   -- subtracted: how saturated/high-view-count the space already is

Weights and per-game/per-format multipliers come from config/formula.yaml,
which the learning loop (learning/feedback_loop.py) rewrites based on real
analytics -- so this scorer gets smarter over time without code changes.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field

from core.config import get_formula
from core.logging_setup import get_logger

log = get_logger("research.viral_scorer")

CURIOSITY_WORDS = [
    "secret", "hidden", "nobody", "no one", "actually", "really", "wait",
    "why", "how", "what happens", "shouldn't", "impossible", "rare",
    "worst", "best", "insane", "weird", "creepy", "glitch", "myth",
    "banned", "removed", "forgot", "forgotten", "mistake",
]


@dataclass
class ScoreBreakdown:
    popularity: float = 0.0
    growth_rate: float = 0.0
    search_demand: float = 0.0
    novelty: float = 0.0
    hook_potential: float = 0.0
    surprise_potential: float = 0.0
    competition_penalty: float = 0.0
    game_multiplier: float = 1.0
    format_multiplier: float = 1.0
    total: float = 0.0
    notes: list[str] = field(default_factory=list)


def _normalize(value: float, lo: float, hi: float) -> float:
    if hi <= lo:
        return 0.0
    return max(0.0, min(100.0, (value - lo) / (hi - lo) * 100))


def _popularity_from_signals(signals: dict) -> tuple[float, float]:
    """Returns (popularity_0_100, growth_rate_0_100)."""
    yt = signals.get("youtube", [])
    views = [s.get("avg_recent_views", 0) for s in yt if s.get("avg_recent_views")]
    popularity = _normalize(max(views) if views else 0, 0, 2_000_000)

    reddit = signals.get("reddit", [])
    reddit_engagement = sum(s.get("total_score", 0) + s.get("total_comments", 0) for s in reddit)
    popularity = max(popularity, _normalize(reddit_engagement, 0, 20_000))

    growths = [s.get("growth_rate", 0) for s in signals.get("google_trends", [])]
    growth = _normalize(max(growths) if growths else 0, -0.5, 2.0)
    return popularity, growth


def _search_demand(signals: dict) -> float:
    yt = signals.get("youtube", [])
    result_counts = [s.get("result_count", 0) for s in yt]
    total_results = sum(result_counts)
    return _normalize(total_results, 0, 100)


def _competition_penalty(signals: dict) -> float:
    """High when a handful of existing videos already dominate view counts
    for this exact term -- i.e. the easy version of this idea is taken."""
    yt = signals.get("youtube", [])
    top_views = []
    for s in yt:
        top_views.extend(s.get("top_view_counts", [])[:3])
    if not top_views:
        return 0.0
    saturation = _normalize(max(top_views), 0, 5_000_000)
    return saturation * 0.4  # penalty is capped at 40% of full scale


def _text_curiosity_score(text: str) -> float:
    lowered = text.lower()
    hits = sum(1 for w in CURIOSITY_WORDS if w in lowered)
    has_question = "?" in text
    ends_open = not text.strip().endswith((".", "!")) or "..." in text
    score = hits * 15 + (20 if has_question else 0) + (10 if ends_open else 0)
    length_penalty = 10 if len(text.split()) > 18 else 0  # hooks should be short
    return max(0.0, min(100.0, score - length_penalty))


def _novelty_score(hook: str, recent_hooks: list[str]) -> float:
    """Penalizes near-duplicate hooks vs recently produced ones (cheap
    token-overlap check -- avoids pulling in an embedding model just for
    this)."""
    if not recent_hooks:
        return 100.0
    hook_tokens = set(re.findall(r"\w+", hook.lower()))
    if not hook_tokens:
        return 50.0
    max_overlap = 0.0
    for prior in recent_hooks:
        prior_tokens = set(re.findall(r"\w+", prior.lower()))
        if not prior_tokens:
            continue
        overlap = len(hook_tokens & prior_tokens) / len(hook_tokens | prior_tokens)
        max_overlap = max(max_overlap, overlap)
    return max(0.0, 100.0 - max_overlap * 150)


def score_concept(concept: dict, signals: dict, recent_hooks: list[str] | None = None) -> ScoreBreakdown:
    """`concept` needs keys: game, format, hook, surprise.
    `signals` is the dict returned by trend_aggregator.gather_signals_for_game.
    """
    formula = get_formula()
    weights = formula["scoring_weights"]
    game_mult = formula.get("game_performance_multiplier", {}).get(concept["game"], 1.0)
    format_mult = formula.get("format_performance_multiplier", {}).get(concept["format"], 1.0)

    popularity, growth = _popularity_from_signals(signals)
    demand = _search_demand(signals)
    novelty = _novelty_score(concept["hook"], recent_hooks or [])
    hook_pot = _text_curiosity_score(concept["hook"])
    surprise_pot = _text_curiosity_score(concept.get("surprise", ""))
    penalty = _competition_penalty(signals)

    raw_total = (
        weights["popularity"] * popularity
        + weights["growth_rate"] * growth
        + weights["search_demand"] * demand
        + weights["novelty"] * novelty
        + weights["hook_potential"] * hook_pot
        + weights["surprise_potential"] * surprise_pot
        - weights["competition_penalty"] * penalty
    )
    total = max(0.0, min(100.0, raw_total * game_mult * format_mult))

    notes = []
    if popularity < 20:
        notes.append("Low recent view/engagement volume for this topic.")
    if hook_pot < 30:
        notes.append("Hook line is weak on curiosity triggers -- consider regenerating.")
    if penalty > 25:
        notes.append("This exact angle looks saturated by existing high-view videos.")

    return ScoreBreakdown(
        popularity=popularity, growth_rate=growth, search_demand=demand,
        novelty=novelty, hook_potential=hook_pot, surprise_potential=surprise_pot,
        competition_penalty=penalty, game_multiplier=game_mult,
        format_multiplier=format_mult, total=round(total, 1), notes=notes,
    )
