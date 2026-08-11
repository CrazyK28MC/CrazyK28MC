"""Expands a scored idea (hook/setup/escalation/surprise/payoff) into a full
narration script with per-beat timing, using formula.yaml's beat windows and
target duration. Also estimates spoken duration (words / speaking-rate) so
downstream stages (TTS, clip selection) can plan without a real render.
"""
from __future__ import annotations

from dataclasses import dataclass

from core.config import get_formula
from core.llm import LLMError, generate_json, sounds_too_ai
from core.logging_setup import get_logger

log = get_logger("scripting.script_generator")

# Average natural speaking pace for narrated Shorts-style delivery.
WORDS_PER_SECOND = 2.6

SYSTEM_PROMPT = """You punch up short video narration lines to sound like a \
real person talking fast and excited, not a script being read. Casual \
internet gaming language. Short sentences. No filler words. You never \
reference real creators or channels. Always return valid JSON."""

POLISH_PROMPT_TEMPLATE = """Turn these rough beats into punchy spoken narration \
lines for a {duration}-second YouTube Short about {game}. Keep the same \
meaning and order, just make each line sound natural when spoken out loud \
fast, and split the escalation beats (separated by " | ") into individual \
short lines.

hook: {hook}
setup: {setup}
escalation beats: {escalation}
surprise: {surprise}
payoff: {payoff}

Return ONLY this JSON schema:
{{"hook_line": "...", "setup_lines": ["...", "..."], \
"escalation_lines": ["...", "...", "..."], "surprise_line": "...", \
"payoff_line": "...", "replay_hook_line": "... or null"}}
"""


@dataclass
class ScriptBeat:
    beat: str
    text: str
    start_pct: float
    end_pct: float


def _estimate_duration(all_lines: list[str]) -> float:
    total_words = sum(len(line.split()) for line in all_lines)
    return round(total_words / WORDS_PER_SECOND, 1)


def _fallback_polish(idea: dict) -> dict:
    """Used if the LLM is unreachable/malfunctioning -- keeps the pipeline
    running with the raw idea beats rather than hard-failing."""
    escalation_lines = [s.strip() for s in idea["escalation"].split("|") if s.strip()]
    return {
        "hook_line": idea["hook"],
        "setup_lines": [idea["setup"]],
        "escalation_lines": escalation_lines,
        "surprise_line": idea["surprise"],
        "payoff_line": idea["payoff"],
        "replay_hook_line": None,
    }


def generate_script(idea: dict) -> tuple[list[ScriptBeat], str, float]:
    """Returns (beats, full_narration_text, est_duration_seconds)."""
    formula = get_formula()
    target = formula["target_duration_seconds"]

    prompt = POLISH_PROMPT_TEMPLATE.format(
        duration=target["ideal"], game=idea["game"], hook=idea["hook"],
        setup=idea["setup"], escalation=idea["escalation"],
        surprise=idea["surprise"], payoff=idea["payoff"],
    )
    try:
        polished = generate_json(prompt, system=SYSTEM_PROMPT, temperature=0.8)
        required = {"hook_line", "setup_lines", "escalation_lines", "surprise_line", "payoff_line"}
        if not required.issubset(polished.keys()):
            raise LLMError("polish response missing required keys")
    except LLMError as e:
        log.warning("Script polishing failed (%s); using raw idea beats.", e)
        polished = _fallback_polish(idea)

    flat_check = " ".join(
        [polished["hook_line"], *polished["setup_lines"], *polished["escalation_lines"],
         polished["surprise_line"], polished["payoff_line"]]
    )
    if sounds_too_ai(flat_check):
        log.info("Polished script tripped AI-phrasing filter; falling back to raw idea beats.")
        polished = _fallback_polish(idea)

    beat_windows = {b["name"]: b["window_pct"] for b in formula["beats"]}

    beats: list[ScriptBeat] = []
    hook_lines = [polished["hook_line"]]
    beats.append(_beat("hook", " ".join(hook_lines), beat_windows["hook"]))
    beats.append(_beat("setup", " ".join(polished["setup_lines"]), beat_windows["setup"]))

    esc_window = beat_windows["escalation"]
    esc_lines = polished["escalation_lines"] or [idea["escalation"]]
    span = esc_window[1] - esc_window[0]
    for i, line in enumerate(esc_lines):
        start = esc_window[0] + span * (i / len(esc_lines))
        end = esc_window[0] + span * ((i + 1) / len(esc_lines))
        beats.append(_beat("escalation", line, (start, end)))

    beats.append(_beat("surprise", polished["surprise_line"], beat_windows["surprise"]))
    payoff_text = polished["payoff_line"]
    if polished.get("replay_hook_line"):
        payoff_text += " " + polished["replay_hook_line"]
    beats.append(_beat("payoff", payoff_text, beat_windows["payoff"]))

    all_lines = [b.text for b in beats]
    est_duration = _estimate_duration(all_lines)
    min_d, max_d = target["min"], target["max"]
    if est_duration < min_d:
        log.info("Estimated duration %.1fs below min %ss -- script will run short, acceptable.",
                  est_duration, min_d)
    elif est_duration > max_d:
        log.warning("Estimated duration %.1fs exceeds max %ss -- trimming escalation beats.",
                    est_duration, max_d)
        beats, all_lines = _trim_to_fit(beats, max_d)
        est_duration = _estimate_duration(all_lines)

    full_narration = " ".join(all_lines)
    return beats, full_narration, est_duration


def _beat(name: str, text: str, window_pct: tuple[float, float]) -> ScriptBeat:
    return ScriptBeat(beat=name, text=text.strip(), start_pct=window_pct[0], end_pct=window_pct[1])


def _trim_to_fit(beats: list[ScriptBeat], max_duration: float) -> tuple[list[ScriptBeat], list[str]]:
    escalation_idxs = [i for i, b in enumerate(beats) if b.beat == "escalation"]
    trimmed = list(beats)
    while escalation_idxs and _estimate_duration([b.text for b in trimmed]) > max_duration:
        drop_idx = escalation_idxs.pop()  # drop the last escalation beat first
        trimmed.pop(drop_idx)
    return trimmed, [b.text for b in trimmed]
