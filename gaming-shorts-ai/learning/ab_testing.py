"""Lightweight A/B tracking for titles/hooks: records every variant the
metadata/concept generators produced, marks which one was actually used,
and (once analytics exist) reports which variant *style* -- not exact
text, styles don't repeat -- correlates with better retention/CTR proxies.
This satisfies "don't upload duplicate videos repeatedly, use performance
data to determine which creative patterns work best" without ever
publishing more than one video per concept.
"""
from __future__ import annotations

import random
import sqlite3

from core.db import dumps, now
from core.logging_setup import get_logger

log = get_logger("learning.ab_testing")


def record_variants(conn: sqlite3.Connection, video_id: int, variant_type: str,
                     variants: list[str], chosen_text: str) -> None:
    for text in variants:
        conn.execute(
            "INSERT INTO ab_variants (video_id, variant_type, variant_text, chosen, created_at) "
            "VALUES (?,?,?,?,?)",
            (video_id, variant_type, text, int(text == chosen_text), now()),
        )


def pick_title_variant(titles: list[str], epsilon: float = 0.2) -> str:
    """Epsilon-greedy pick: mostly take the LLM's first (highest-confidence)
    suggestion, but occasionally (epsilon) pick a different variant so the
    dataset accumulates enough diversity for the learning loop to compare
    styles later instead of always reinforcing whatever was generated
    first."""
    if len(titles) <= 1:
        return titles[0] if titles else ""
    if random.random() < epsilon:
        return random.choice(titles[1:])
    return titles[0]


def title_length_performance(conn: sqlite3.Connection) -> dict:
    """Quick structural signal: do shorter or longer titles correlate with
    better average_view_percentage in what's been uploaded so far."""
    rows = conn.execute(
        """
        SELECT v.title, a.avg_view_percentage
        FROM videos v JOIN analytics a ON a.video_id = v.id
        WHERE v.title IS NOT NULL AND a.avg_view_percentage IS NOT NULL
        AND a.id IN (SELECT MAX(id) FROM analytics GROUP BY video_id)
        """
    ).fetchall()
    if not rows:
        return {}
    buckets = {"short (<30 chars)": [], "medium (30-50)": [], "long (>50)": []}
    for row in rows:
        length = len(row["title"] or "")
        key = "short (<30 chars)" if length < 30 else "medium (30-50)" if length <= 50 else "long (>50)"
        buckets[key].append(row["avg_view_percentage"])
    return {
        k: {"n": len(v), "avg_retention_pct": round(sum(v) / len(v), 1)}
        for k, v in buckets.items() if v
    }
