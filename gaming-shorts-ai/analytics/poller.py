"""Polls YouTube Analytics for every uploaded video old enough to have
stable data (config.analytics.poll_after_hours), stores a snapshot in the
`analytics` table. Called on a timer by orchestrator/scheduler.py; the
learning loop then reads accumulated snapshots via core.db.analytics_join_videos.
"""
from __future__ import annotations

import time

from core.config import get_config, get_channels
from core.db import get_conn, insert_analytics
from core.logging_setup import get_logger
from publishing.youtube_analytics import get_video_analytics

log = get_logger("analytics.poller")


def poll_all_channels() -> int:
    poll_after_hours = get_config()["analytics"]["poll_after_hours"]
    cutoff = time.time() - poll_after_hours * 3600
    total_polled = 0

    for channel_id in get_channels():
        with get_conn() as conn:
            rows = conn.execute(
                "SELECT * FROM videos WHERE channel_id=? AND youtube_video_id IS NOT NULL "
                "AND stage='uploaded' AND created_at <= ?",
                (channel_id, cutoff),
            ).fetchall()

        for row in rows:
            try:
                result = get_video_analytics(channel_id, row["youtube_video_id"])
            except Exception as e:
                log.warning("Analytics poll failed for video %s: %s", row["id"], e)
                continue
            if result is None:
                continue
            with get_conn() as conn:
                insert_analytics(
                    conn, video_id=row["id"], youtube_video_id=row["youtube_video_id"],
                    views=result.views, avg_view_duration_seconds=result.avg_view_duration_seconds,
                    avg_view_percentage=result.avg_view_percentage, likes=result.likes,
                    comments=result.comments, shares=result.shares,
                    subscribers_gained=result.subscribers_gained,
                    swiped_away_pct=result.swiped_away_pct,
                    traffic_source_json=result.traffic_source_json,
                )
            total_polled += 1

    log.info("Analytics poll complete: %d videos updated", total_polled)
    return total_polled
