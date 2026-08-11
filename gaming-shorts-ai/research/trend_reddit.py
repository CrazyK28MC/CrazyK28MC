"""Reddit signal via the public, unauthenticated .json endpoints
(https://www.reddit.com/r/<sub>/top.json) -- no OAuth app needed for
read-only public listings. Rate-limited and occasionally blocked by IP,
so this is treated as a soft signal with caching and graceful failure.
"""
from __future__ import annotations

import time
from dataclasses import dataclass, field

import requests

from core.config import get_config
from core.logging_setup import get_logger

log = get_logger("research.trend_reddit")

_last_call_ts = 0.0
_MIN_INTERVAL_SECONDS = 2.0  # be a polite, cacheable citizen of a free endpoint


@dataclass
class RedditSignal:
    subreddit: str
    source: str = "reddit"
    top_posts: list[dict] = field(default_factory=list)
    total_score: int = 0
    total_comments: int = 0


def subreddit_top_today(subreddit: str, limit: int = 15) -> RedditSignal | None:
    global _last_call_ts
    elapsed = time.time() - _last_call_ts
    if elapsed < _MIN_INTERVAL_SECONDS:
        time.sleep(_MIN_INTERVAL_SECONDS - elapsed)

    ua = get_config()["research"]["reddit_user_agent"]
    url = f"https://www.reddit.com/r/{subreddit}/top.json"
    try:
        r = requests.get(
            url, params={"limit": limit, "t": "day"}, headers={"User-Agent": ua}, timeout=10
        )
        _last_call_ts = time.time()
        if not r.ok:
            log.warning("Reddit fetch for r/%s returned %s", subreddit, r.status_code)
            return None
        data = r.json()
        posts = []
        total_score = 0
        total_comments = 0
        for child in data.get("data", {}).get("children", []):
            d = child.get("data", {})
            posts.append({
                "title": d.get("title", ""),
                "score": d.get("score", 0),
                "num_comments": d.get("num_comments", 0),
                "url": f"https://reddit.com{d.get('permalink', '')}",
            })
            total_score += d.get("score", 0)
            total_comments += d.get("num_comments", 0)
        return RedditSignal(
            subreddit=subreddit, top_posts=posts,
            total_score=total_score, total_comments=total_comments,
        )
    except Exception as e:
        log.warning("Reddit fetch failed for r/%s: %s", subreddit, e)
        return None
