"""YouTube Data API v3 trend signal: search volume proxy + most-popular
gaming videos. Free tier: 10,000 quota units/day. search.list costs 100
units/call, videos.list costs 1 unit/call -- so this module budgets calls
carefully and stops once close to config.research.youtube_api_quota_reserve_units.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Optional

from core.config import env, get_config
from core.logging_setup import get_logger

log = get_logger("research.trend_youtube")

GAMING_CATEGORY_ID = "20"
SEARCH_COST = 100
LIST_COST = 1


@dataclass
class YouTubeSignal:
    term: str
    source: str = "youtube"
    result_count: int = 0
    top_view_counts: list[int] = field(default_factory=list)
    avg_recent_views: float = 0.0
    sample_titles: list[str] = field(default_factory=list)


class QuotaTracker:
    """Simple in-process quota counter, reset per research run. A real quota
    guard against the daily cap would need cross-process persistence -- for
    a system running a few research passes a day, an in-memory budget per
    run plus the `reserve` headroom is sufficient and avoids adding a second
    datastore just for a counter."""

    def __init__(self, budget: int):
        self.budget = budget
        self.used = 0

    def can_spend(self, cost: int) -> bool:
        return (self.used + cost) <= self.budget

    def spend(self, cost: int) -> None:
        self.used += cost


def _get_client():
    from googleapiclient.discovery import build
    api_key = env("YOUTUBE_API_KEY", required=True)
    return build("youtube", "v3", developerKey=api_key, cache_discovery=False)


def search_signal(term: str, quota: QuotaTracker) -> Optional[YouTubeSignal]:
    if not quota.can_spend(SEARCH_COST):
        log.info("Skipping YouTube search for %r: quota budget exhausted", term)
        return None
    try:
        yt = _get_client()
        resp = yt.search().list(
            q=term, part="snippet", type="video", order="date",
            publishedAfter=_days_ago_iso(7), maxResults=15,
            videoCategoryId=GAMING_CATEGORY_ID,
        ).execute()
        quota.spend(SEARCH_COST)
        video_ids = [item["id"]["videoId"] for item in resp.get("items", [])]
        titles = [item["snippet"]["title"] for item in resp.get("items", [])][:5]
        if not video_ids:
            return YouTubeSignal(term=term, result_count=0)

        if not quota.can_spend(LIST_COST):
            return YouTubeSignal(term=term, result_count=len(video_ids), sample_titles=titles)

        stats_resp = yt.videos().list(part="statistics", id=",".join(video_ids)).execute()
        quota.spend(LIST_COST)
        view_counts = [
            int(item["statistics"].get("viewCount", 0)) for item in stats_resp.get("items", [])
        ]
        avg_views = sum(view_counts) / len(view_counts) if view_counts else 0.0
        return YouTubeSignal(
            term=term, result_count=len(video_ids), top_view_counts=sorted(view_counts, reverse=True),
            avg_recent_views=avg_views, sample_titles=titles,
        )
    except Exception as e:
        log.warning("YouTube search signal failed for %r: %s", term, e)
        return None


def most_popular_gaming(region_code: str = "US", quota: Optional[QuotaTracker] = None) -> list[dict]:
    """videos.list chart=mostPopular filtered to gaming category -- cheap
    (1 unit) global "what's hot right now" signal, independent of any
    specific search term."""
    if quota is not None and not quota.can_spend(LIST_COST):
        return []
    try:
        yt = _get_client()
        resp = yt.videos().list(
            part="snippet,statistics", chart="mostPopular", regionCode=region_code,
            videoCategoryId=GAMING_CATEGORY_ID, maxResults=25,
        ).execute()
        if quota is not None:
            quota.spend(LIST_COST)
        return [
            {
                "title": item["snippet"]["title"],
                "views": int(item["statistics"].get("viewCount", 0)),
                "channel": item["snippet"]["channelTitle"],
            }
            for item in resp.get("items", [])
        ]
    except Exception as e:
        log.warning("YouTube most-popular lookup failed: %s", e)
        return []


def _days_ago_iso(days: int) -> str:
    import datetime

    dt = datetime.datetime.utcnow() - datetime.timedelta(days=days)
    return dt.strftime("%Y-%m-%dT%H:%M:%SZ")


def new_quota_tracker() -> QuotaTracker:
    cfg = get_config()["research"]
    daily_cap = 10_000
    budget = daily_cap - cfg["youtube_api_quota_reserve_units"]
    return QuotaTracker(budget=budget)
