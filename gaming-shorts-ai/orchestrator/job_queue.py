"""SQLite-backed job queue + single worker loop. Deliberately simple (no
Celery/Redis) -- this system runs a handful of jobs per day on one machine,
and the dashboard needs to read job status directly from the same SQLite
file the worker writes to, so a shared DB *is* the simplest correct design
here, not a shortcut.
"""
from __future__ import annotations

import threading
import time
import traceback

from core.config import get_config
from core.db import (append_job_log, get_conn, next_pending_job, update_job,
                       update_video)
from core.logging_setup import get_logger
from orchestrator.pipeline import PipelineError, produce_video, publish_existing
from research.trend_aggregator import gather_all
from learning.feedback_loop import run_learning_pass

log = get_logger("orchestrator.job_queue")

_worker_thread: threading.Thread | None = None
_stop_event = threading.Event()
_current_job_id: int | None = None


def _run_job(job) -> None:
    global _current_job_id
    job_id = job["id"]
    _current_job_id = job_id
    payload = __import__("json").loads(job["payload"] or "{}")

    with get_conn() as conn:
        update_job(conn, job_id, status="running", started_at=time.time())
        append_job_log(conn, job_id, f"Started job type={job['job_type']} payload={payload}")

    def progress(msg: str) -> None:
        with get_conn() as conn:
            append_job_log(conn, job_id, msg)
        log.info("[job %s] %s", job_id, msg)

    try:
        if job["job_type"] == "produce_video":
            result = produce_video(
                job["channel_id"], game=payload.get("game"), progress=progress,
                publish=payload.get("publish", True),
            )
            with get_conn() as conn:
                update_job(conn, job_id, status="done", video_id=result.video_id,
                           result={"stage": result.stage, "message": result.message,
                                    "youtube_video_id": result.youtube_video_id},
                           finished_at=time.time())
                append_job_log(conn, job_id, f"Done: {result.message}")

        elif job["job_type"] == "publish_video":
            result = publish_existing(payload["video_id"], progress=progress)
            with get_conn() as conn:
                update_job(conn, job_id, status="done", video_id=result.video_id,
                           result={"stage": result.stage, "message": result.message,
                                    "youtube_video_id": result.youtube_video_id},
                           finished_at=time.time())
                append_job_log(conn, job_id, f"Done: {result.message}")

        elif job["job_type"] == "run_research":
            games = payload.get("games", [])
            gather_all(games, include_wildcard=True, use_cache=False)
            with get_conn() as conn:
                update_job(conn, job_id, status="done", result={"games": games}, finished_at=time.time())
                append_job_log(conn, job_id, f"Research refreshed for {games}")

        elif job["job_type"] == "run_learning_loop":
            report = run_learning_pass()
            with get_conn() as conn:
                update_job(conn, job_id, status="done",
                           result={"notes": report.notes, "changes": report.multiplier_changes},
                           finished_at=time.time())
                append_job_log(conn, job_id, f"Learning pass: {report.notes}")

        else:
            raise ValueError(f"Unknown job_type: {job['job_type']}")

    except PipelineError as e:
        # Expected "no idea cleared the bar this run" outcome -- not a crash.
        with get_conn() as conn:
            update_job(conn, job_id, status="done", result={"message": str(e)}, finished_at=time.time())
            append_job_log(conn, job_id, f"No video produced: {e}")
    except Exception as e:
        log.exception("Job %s failed", job_id)
        with get_conn() as conn:
            update_job(conn, job_id, status="failed", result={"error": str(e), "trace": traceback.format_exc()},
                       finished_at=time.time())
            append_job_log(conn, job_id, f"FAILED: {e}")
    finally:
        _current_job_id = None


def worker_loop() -> None:
    poll_interval = get_config()["scheduler"]["poll_interval_seconds"]
    log.info("Job queue worker started (poll interval %ss)", poll_interval)
    while not _stop_event.is_set():
        with get_conn() as conn:
            job = next_pending_job(conn)
        if job:
            _run_job(job)
        else:
            _stop_event.wait(poll_interval)
    log.info("Job queue worker stopped")


def start_worker() -> None:
    global _worker_thread
    if _worker_thread and _worker_thread.is_alive():
        return
    _stop_event.clear()
    _worker_thread = threading.Thread(target=worker_loop, daemon=True, name="job-queue-worker")
    _worker_thread.start()


def stop_worker() -> None:
    _stop_event.set()


def is_running() -> bool:
    return bool(_worker_thread and _worker_thread.is_alive())


def current_job_id() -> int | None:
    return _current_job_id
