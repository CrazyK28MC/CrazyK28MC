"""Combines Google Trends + YouTube + Reddit signals per game into a single
normalized "topic signal" dict, with simple disk caching so re-running
research within cache_ttl_hours doesn't re-spend API quota.
"""
from __future__ import annotations

import hashlib
import json
import time
from pathlib import Path
from typing import Optional

from core.config import get_config, get_games, resolve_path
from core.logging_setup import get_logger
from research import trend_google, trend_reddit, trend_youtube

log = get_logger("research.trend_aggregator")


def _cache_dir() -> Path:
    d = resolve_path("data/research_cache")
    d.mkdir(parents=True, exist_ok=True)
    return d


def _cache_get(key: str) -> Optional[dict]:
    ttl_hours = get_config()["research"]["cache_ttl_hours"]
    path = _cache_dir() / f"{hashlib.md5(key.encode()).hexdigest()}.json"
    if not path.exists():
        return None
    if time.time() - path.stat().st_mtime > ttl_hours * 3600:
        return None
    try:
        return json.loads(path.read_text())
    except Exception:
        return None


def _cache_set(key: str, value: dict) -> None:
    path = _cache_dir() / f"{hashlib.md5(key.encode()).hexdigest()}.json"
    path.write_text(json.dumps(value))


def gather_signals_for_game(game: str, use_cache: bool = True) -> dict:
    """Returns: {game, terms: [...], youtube: [...], reddit: {...}, google_trends: [...]}"""
    cache_key = f"signals::{game}"
    if use_cache:
        cached = _cache_get(cache_key)
        if cached:
            log.info("Using cached research signals for %s", game)
            return cached

    games_cfg = get_games()["games"]
    if game not in games_cfg:
        raise KeyError(f"Unknown game '{game}'. Add it to config/games.yaml.")
    game_cfg = games_cfg[game]

    quota = trend_youtube.new_quota_tracker()
    youtube_signals = []
    for term in game_cfg["search_terms"]:
        sig = trend_youtube.search_signal(term, quota)
        if sig:
            youtube_signals.append(sig.__dict__)

    reddit_signals = []
    for sub in game_cfg.get("subreddits", []):
        sig = trend_reddit.subreddit_top_today(sub)
        if sig:
            reddit_signals.append(sig.__dict__)

    google_signals = []
    for term in game_cfg["search_terms"][:2]:  # Google Trends is the slowest/flakiest; cap calls
        sig = trend_google.google_trends_signal(term)
        if sig:
            google_signals.append(sig.__dict__)

    result = {
        "game": game,
        "gathered_at": time.time(),
        "youtube": youtube_signals,
        "reddit": reddit_signals,
        "google_trends": google_signals,
        "formats": game_cfg.get("formats", []),
    }
    _cache_set(cache_key, result)
    return result


def gather_wildcard_signals(use_cache: bool = True) -> dict:
    """Generic queries not tied to any configured game -- lets newly-trending
    titles surface even before you've added them to games.yaml."""
    cache_key = "signals::wildcard"
    if use_cache:
        cached = _cache_get(cache_key)
        if cached:
            return cached

    games_cfg = get_games()
    quota = trend_youtube.new_quota_tracker()
    youtube_signals = []
    for term in games_cfg.get("wildcard_search_terms", []):
        sig = trend_youtube.search_signal(term, quota)
        if sig:
            youtube_signals.append(sig.__dict__)

    result = {"game": None, "gathered_at": time.time(), "youtube": youtube_signals,
              "reddit": [], "google_trends": [], "formats": []}
    _cache_set(cache_key, result)
    return result


def gather_all(games: list[str], include_wildcard: bool = True, use_cache: bool = True) -> list[dict]:
    results = [gather_signals_for_game(g, use_cache=use_cache) for g in games]
    if include_wildcard:
        results.append(gather_wildcard_signals(use_cache=use_cache))
    return results
