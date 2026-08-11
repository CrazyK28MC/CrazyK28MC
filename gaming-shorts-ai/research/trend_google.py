"""Google Trends signal via pytrends (unofficial but free/keyless API)."""
from __future__ import annotations

from dataclasses import dataclass
from typing import Optional

from core.config import get_config
from core.logging_setup import get_logger

log = get_logger("research.trend_google")


@dataclass
class TrendSignal:
    term: str
    source: str
    interest_now: float       # 0-100, Google's own normalized interest score
    growth_rate: float        # (recent avg - prior avg) / prior avg, can be >1
    raw: dict


def google_trends_signal(term: str, geo: Optional[str] = None) -> Optional[TrendSignal]:
    """Pull the last 7 days of interest-over-time for `term`. Returns None on
    any failure (rate limit, network, no data) -- callers should treat
    Google Trends as one signal among several, never a hard dependency."""
    try:
        from pytrends.request import TrendReq
    except ImportError:
        log.warning("pytrends not installed; skipping Google Trends signal for %r", term)
        return None

    geo = geo or get_config()["research"]["google_trends_geo"]
    try:
        pytrends = TrendReq(hl="en-US", tz=0)
        pytrends.build_payload([term], timeframe="now 7-d", geo=geo)
        df = pytrends.interest_over_time()
        if df is None or df.empty or term not in df.columns:
            return None
        series = df[term]
        if len(series) < 4:
            return None
        midpoint = len(series) // 2
        prior_avg = float(series[:midpoint].mean()) or 0.01
        recent_avg = float(series[midpoint:].mean())
        growth = (recent_avg - prior_avg) / prior_avg
        return TrendSignal(
            term=term, source="google_trends", interest_now=recent_avg,
            growth_rate=growth, raw={"recent_avg": recent_avg, "prior_avg": prior_avg},
        )
    except Exception as e:  # pytrends raises many exception types incl. rate-limit HTML pages
        log.warning("Google Trends lookup failed for %r: %s", term, e)
        return None
