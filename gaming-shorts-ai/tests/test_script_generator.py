import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from scripting.script_generator import _fallback_polish, _estimate_duration


def test_fallback_polish_splits_escalation_beats():
    idea = {
        "hook": "Something is wrong with this world.",
        "setup": "It started with one missing block.",
        "escalation": "Then a second block vanished | Then the sky turned red | Then it spoke",
        "surprise": "It wasn't a glitch.",
        "payoff": "It was a hidden message the whole time.",
    }
    polished = _fallback_polish(idea)
    assert len(polished["escalation_lines"]) == 3
    assert polished["hook_line"] == idea["hook"]


def test_estimate_duration_scales_with_word_count():
    short = _estimate_duration(["hi there"])
    long = _estimate_duration(["this is a much longer line with many more words in it"])
    assert long > short
