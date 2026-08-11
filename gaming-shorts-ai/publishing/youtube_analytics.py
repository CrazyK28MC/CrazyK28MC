"""Pulls per-video performance from the YouTube Analytics API v2. Only
polled for videos >= config.analytics.poll_after_hours old (data has a
24-48h lag, and Shorts retention metrics specifically stabilize slowly).
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timedelta, timezone

from googleapiclient.discovery import build

from core.logging_setup import get_logger
from publishing.youtube_auth import get_credentials

log = get_logger("publishing.youtube_analytics")


@dataclass
class VideoAnalytics:
    views: int
    avg_view_duration_seconds: float
    avg_view_percentage: float
    likes: int
    comments: int
    shares: int
    subscribers_gained: int
    swiped_away_pct: float
    traffic_source_json: dict


def _get_service(channel_id: str):
    creds = get_credentials(channel_id)
    return build("youtubeAnalytics", "v2", credentials=creds, cache_discovery=False)


def get_video_analytics(channel_id: str, youtube_video_id: str, since_days: int = 30) -> VideoAnalytics | None:
    service = _get_service(channel_id)
    end_date = datetime.now(timezone.utc).date()
    start_date = end_date - timedelta(days=since_days)

    try:
        resp = service.reports().query(
            ids="channel==MINE",
            startDate=start_date.isoformat(),
            endDate=end_date.isoformat(),
            metrics="views,averageViewDuration,averageViewPercentage,likes,comments,"
                    "shares,subscribersGained",
            filters=f"video=={youtube_video_id}",
        ).execute()
    except Exception as e:
        log.warning("Analytics query failed for video %s: %s", youtube_video_id, e)
        return None

    rows = resp.get("rows")
    if not rows:
        return None
    row = rows[0]
    views, avg_dur, avg_pct, likes, comments, shares, subs = row

    traffic_json = _get_traffic_sources(service, youtube_video_id, start_date.isoformat(), end_date.isoformat())
    swiped_away_pct = max(0.0, 100.0 - float(avg_pct))  # Shorts-specific "swipe away" approximated
    # as the inverse of average view percentage -- YouTube doesn't expose a
    # dedicated swipe-away metric via the public Analytics API, so this is
    # the closest available proxy, clearly labeled as such wherever it's
    # surfaced (dashboard + learning loop).

    return VideoAnalytics(
        views=int(views), avg_view_duration_seconds=float(avg_dur),
        avg_view_percentage=float(avg_pct), likes=int(likes), comments=int(comments),
        shares=int(shares), subscribers_gained=int(subs),
        swiped_away_pct=swiped_away_pct, traffic_source_json=traffic_json,
    )


def _get_traffic_sources(service, video_id: str, start: str, end: str) -> dict:
    try:
        resp = service.reports().query(
            ids="channel==MINE", startDate=start, endDate=end,
            metrics="views", dimensions="insightTrafficSourceType",
            filters=f"video=={video_id}", sort="-views",
        ).execute()
        return {row[0]: row[1] for row in resp.get("rows", [])}
    except Exception as e:
        log.info("Traffic source query failed for %s: %s", video_id, e)
        return {}
