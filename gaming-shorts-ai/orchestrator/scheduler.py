"""APScheduler-driven cadence: for each enabled channel, enqueues a
`produce_video` job at each of its `upload_times_local` slots, plus a daily
analytics poll + learning pass. This is what "START AUTOMATION" wires up
from the dashboard -- toggling the `automation_enabled` setting is what
actually gates whether scheduled triggers enqueue jobs (so pausing from
the dashboard doesn't require tearing down/rebuilding the scheduler).
"""
from __future__ import annotations

from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

from apscheduler.schedulers.background import BackgroundScheduler
from apscheduler.triggers.cron import CronTrigger

from core.config import get_channels, get_config
from core.db import enqueue_job, get_conn, get_setting, set_setting
from core.logging_setup import get_logger
from orchestrator.job_queue import start_worker

log = get_logger("orchestrator.scheduler")

_scheduler: BackgroundScheduler | None = None


def is_automation_enabled() -> bool:
    with get_conn() as conn:
        return bool(get_setting(conn, "automation_enabled", default=False))


def set_automation_enabled(enabled: bool) -> None:
    with get_conn() as conn:
        set_setting(conn, "automation_enabled", enabled)
    log.info("Automation %s", "ENABLED" if enabled else "DISABLED")


def _maybe_enqueue_produce(channel_id: str) -> None:
    if not is_automation_enabled():
        log.info("Skipping scheduled slot for %s -- automation is paused.", channel_id)
        return
    with get_conn() as conn:
        job_id = enqueue_job(conn, channel_id, "produce_video", {"publish": True})
    log.info("Scheduled slot fired: enqueued produce_video job %s for channel %s", job_id, channel_id)


def _run_analytics_and_learning() -> None:
    if not is_automation_enabled():
        return
    from analytics.poller import poll_all_channels

    poll_all_channels()
    with get_conn() as conn:
        enqueue_job(conn, "system", "run_learning_loop", {})


def next_scheduled_slot_iso(channel_cfg: dict) -> str | None:
    """Used by the pipeline to set YouTube's `publishAt` when a video is
    produced outside its normal slot (e.g. manually triggered from the
    dashboard) -- schedules it into the *next* configured upload slot
    instead of publishing immediately, so manual runs don't flood the
    channel. Returns None (publish immediately) if the channel has no
    configured slots."""
    times = channel_cfg.get("upload_times_local", [])
    if not times:
        return None
    tz = ZoneInfo(channel_cfg.get("timezone", "UTC"))
    now_local = datetime.now(tz)
    candidates = []
    for offset_days in (0, 1):
        day = now_local + timedelta(days=offset_days)
        for t in times:
            hh, mm = map(int, t.split(":"))
            candidate = day.replace(hour=hh, minute=mm, second=0, microsecond=0)
            if candidate > now_local:
                candidates.append(candidate)
    if not candidates:
        return None
    soonest = min(candidates)
    return soonest.astimezone(ZoneInfo("UTC")).strftime("%Y-%m-%dT%H:%M:%SZ")


def build_scheduler() -> BackgroundScheduler:
    scheduler = BackgroundScheduler()
    channels = get_channels()
    for channel_id, cfg in channels.items():
        if not cfg.get("enabled", True):
            continue
        tz = ZoneInfo(cfg.get("timezone", "UTC"))
        for slot in cfg.get("upload_times_local", []):
            hh, mm = map(int, slot.split(":"))
            scheduler.add_job(
                _maybe_enqueue_produce, CronTrigger(hour=hh, minute=mm, timezone=tz),
                args=[channel_id], id=f"produce_{channel_id}_{slot}", replace_existing=True,
            )
            log.info("Scheduled channel '%s' to produce at %s %s", channel_id, slot, tz)

    poll_hours = get_config()["analytics"]["poll_interval_hours"]
    scheduler.add_job(
        _run_analytics_and_learning, "interval", hours=poll_hours,
        id="analytics_and_learning", replace_existing=True,
    )
    return scheduler


def start_scheduler() -> BackgroundScheduler:
    global _scheduler
    start_worker()
    if _scheduler is None:
        _scheduler = build_scheduler()
        _scheduler.start()
        log.info("Scheduler started.")
    return _scheduler


def stop_scheduler() -> None:
    global _scheduler
    if _scheduler is not None:
        _scheduler.shutdown(wait=False)
        _scheduler = None
        log.info("Scheduler stopped.")
