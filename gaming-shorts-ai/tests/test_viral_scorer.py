"""Tests for the pieces that don't need ffmpeg/Ollama/YouTube credentials --
run these with `pytest` right after install to sanity-check the scoring and
script-timing logic before wiring up the heavier local services.
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from research.viral_scorer import score_concept, _text_curiosity_score, _novelty_score


def test_curiosity_score_rewards_hooks_with_trigger_words():
    strong = _text_curiosity_score("Nobody knows why this secret room exists...")
    weak = _text_curiosity_score("This is a video about a game.")
    assert strong > weak


def test_novelty_penalizes_near_duplicate_hooks():
    hook = "I found a secret room nobody talks about"
    recent = ["I found a secret room nobody mentions"]
    novel_score = _novelty_score(hook, [])
    duped_score = _novelty_score(hook, recent)
    assert novel_score > duped_score


def test_score_concept_returns_bounded_total():
    concept = {"game": "Minecraft", "format": "mystery",
               "hook": "Something is seriously wrong with this world...",
               "surprise": "It wasn't a glitch. It was intentional."}
    signals = {"youtube": [{"avg_recent_views": 500000, "result_count": 12}],
               "reddit": [{"total_score": 5000, "total_comments": 800}],
               "google_trends": [{"growth_rate": 0.8}]}
    breakdown = score_concept(concept, signals)
    assert 0 <= breakdown.total <= 100
