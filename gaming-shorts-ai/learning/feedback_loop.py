"""The AI learning loop: reads accumulated analytics, figures out which
games/formats/hooks/lengths/editing choices actually retain viewers, and
rewrites config/formula.yaml's per-game and per-format multipliers so
future viral_scorer.score_concept() calls favor what's working.

Directly implements the brief's example: "If Minecraft mystery videos
average 80% retention while generic Minecraft facts average 48%,
automatically increase the percentage of mystery videos" -- that's exactly
what adjust_format_multipliers does, driven by avg_view_percentage.
"""
from __future__ import annotations

import sqlite3
from dataclasses import dataclass, field

from core.config import get_formula, save_formula, get_config
from core.db import analytics_join_videos, get_conn
from core.logging_setup import get_logger

log = get_logger("learning.feedback_loop")

MIN_MULTIPLIER, MAX_MULTIPLIER = 0.5, 1.6
ADJUSTMENT_RATE = 0.15   # how aggressively a single learning pass nudges multipliers


@dataclass
class LearningReport:
    game_stats: dict = field(default_factory=dict)
    format_stats: dict = field(default_factory=dict)
    multiplier_changes: dict = field(default_factory=dict)
    notes: list[str] = field(default_factory=list)


def _group_stats(rows: list[sqlite3.Row], key: str) -> dict[str, dict]:
    buckets: dict[str, list[sqlite3.Row]] = {}
    for row in rows:
        buckets.setdefault(row[key], []).append(row)

    stats = {}
    for name, group in buckets.items():
        n = len(group)
        avg_retention = sum(r["avg_view_percentage"] or 0 for r in group) / n
        avg_views = sum(r["views"] or 0 for r in group) / n
        stats[name] = {"n": n, "avg_retention_pct": round(avg_retention, 1), "avg_views": round(avg_views, 1)}
    return stats


def _rescale_multipliers(stats: dict, current: dict, min_samples: int) -> tuple[dict, dict]:
    eligible = {name: s for name, s in stats.items() if s["n"] >= min_samples}
    if len(eligible) < 2:
        return current, {}

    overall_avg = sum(s["avg_retention_pct"] for s in eligible.values()) / len(eligible)
    changes = {}
    updated = dict(current)
    for name, s in eligible.items():
        relative = (s["avg_retention_pct"] - overall_avg) / max(overall_avg, 1e-6)
        prior = current.get(name, 1.0)
        target = 1.0 + relative
        new_val = prior + (target - prior) * ADJUSTMENT_RATE
        new_val = max(MIN_MULTIPLIER, min(MAX_MULTIPLIER, new_val))
        if abs(new_val - prior) > 0.01:
            changes[name] = {"from": round(prior, 3), "to": round(new_val, 3)}
        updated[name] = round(new_val, 3)
    return updated, changes


def run_learning_pass(since_days: int = 90) -> LearningReport:
    with get_conn() as conn:
        rows = analytics_join_videos(conn, since_days=since_days)

    report = LearningReport()
    if not rows:
        report.notes.append("No analytics data yet -- nothing to learn from.")
        return report

    min_samples = get_config()["analytics"]["learning_min_samples_per_bucket"]
    formula = get_formula()

    game_stats = _group_stats(rows, "game")
    format_stats = _group_stats(rows, "format")
    report.game_stats = game_stats
    report.format_stats = format_stats

    new_game_mult, game_changes = _rescale_multipliers(
        game_stats, formula.get("game_performance_multiplier", {}), min_samples
    )
    new_format_mult, format_changes = _rescale_multipliers(
        format_stats, formula.get("format_performance_multiplier", {}), min_samples
    )

    formula["game_performance_multiplier"] = new_game_mult
    formula["format_performance_multiplier"] = new_format_mult
    save_formula(formula)

    report.multiplier_changes = {"games": game_changes, "formats": format_changes}
    if not game_changes and not format_changes:
        report.notes.append(
            f"No bucket had >= {min_samples} samples yet, or all buckets performed "
            f"similarly -- multipliers unchanged this pass."
        )
    else:
        for name, change in {**game_changes, **format_changes}.items():
            report.notes.append(f"{name}: multiplier {change['from']} -> {change['to']}")

    log.info("Learning pass complete: %d game buckets, %d format buckets, %d multiplier changes",
              len(game_stats), len(format_stats), len(game_changes) + len(format_changes))
    return report
