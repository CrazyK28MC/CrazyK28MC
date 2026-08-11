"""Mobile-first control dashboard. Zero JS build step (server-rendered
Jinja2 + a little vanilla JS for polling) so it starts instantly and is
easy to extend. Run with:

  python -m uvicorn dashboard.app:app --host 0.0.0.0 --port 8420

Then open http://<your-pc-lan-ip>:8420 from your phone (see README §7 for
from-anywhere access via Tailscale).
"""
from __future__ import annotations

from pathlib import Path

from fastapi import FastAPI, Form, Request
from fastapi.responses import RedirectResponse
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates

from core.config import get_channels, get_formula, save_channels
from core.db import (get_conn, get_video, init_db, list_jobs, list_videos,
                       enqueue_job)
from core.logging_setup import get_logger
from gameplay.footage_library import footage_count_by_game
from orchestrator.job_queue import current_job_id, is_running as worker_running
from orchestrator.scheduler import (is_automation_enabled, set_automation_enabled,
                                      start_scheduler, stop_scheduler)

log = get_logger("dashboard.app")

BASE_DIR = Path(__file__).resolve().parent
app = FastAPI(title="Gaming Shorts AI Factory")
app.mount("/static", StaticFiles(directory=str(BASE_DIR / "static")), name="static")
templates = Jinja2Templates(directory=str(BASE_DIR / "templates"))


@app.on_event("startup")
def _startup():
    init_db()
    start_scheduler()
    log.info("Dashboard started.")


@app.get("/")
def home(request: Request):
    channels = get_channels()
    with get_conn() as conn:
        jobs = list_jobs(conn, limit=10)
        videos = list_videos(conn, limit=10)
    footage_counts = footage_count_by_game()
    return templates.TemplateResponse("index.html", {
        "request": request, "channels": channels, "jobs": jobs, "videos": videos,
        "automation_enabled": is_automation_enabled(), "worker_running": worker_running(),
        "current_job_id": current_job_id(), "footage_counts": footage_counts,
    })


@app.post("/automation/start")
def automation_start():
    set_automation_enabled(True)
    return RedirectResponse("/", status_code=303)


@app.post("/automation/stop")
def automation_stop():
    set_automation_enabled(False)
    return RedirectResponse("/", status_code=303)


@app.post("/produce")
def produce_now(channel_id: str = Form(...), game: str = Form(""), draft: str = Form("")):
    with get_conn() as conn:
        enqueue_job(conn, channel_id, "produce_video",
                    {"game": game or None, "publish": draft != "on"})
    return RedirectResponse("/jobs", status_code=303)


@app.get("/jobs")
def jobs_page(request: Request):
    with get_conn() as conn:
        jobs = list_jobs(conn, limit=50)
    return templates.TemplateResponse("jobs.html", {"request": request, "jobs": jobs,
                                                       "current_job_id": current_job_id()})


@app.get("/jobs/{job_id}")
def job_detail(request: Request, job_id: int):
    with get_conn() as conn:
        job = conn.execute("SELECT * FROM jobs WHERE id=?", (job_id,)).fetchone()
    return templates.TemplateResponse("job_detail.html", {"request": request, "job": job})


@app.get("/videos")
def videos_page(request: Request, channel_id: str = ""):
    with get_conn() as conn:
        videos = list_videos(conn, channel_id=channel_id or None, limit=100)
    return templates.TemplateResponse("videos.html", {"request": request, "videos": videos,
                                                         "channel_id": channel_id})


@app.get("/videos/{video_id}")
def video_detail(request: Request, video_id: int):
    with get_conn() as conn:
        video = get_video(conn, video_id)
    return templates.TemplateResponse("video_detail.html", {"request": request, "video": video})


@app.post("/videos/{video_id}/publish")
def video_publish(video_id: int):
    with get_conn() as conn:
        video = get_video(conn, video_id)
        enqueue_job(conn, video["channel_id"], "publish_video", {"video_id": video_id})
    return RedirectResponse(f"/videos/{video_id}", status_code=303)


@app.get("/settings")
def settings_page(request: Request):
    channels = get_channels()
    formula = get_formula()
    return templates.TemplateResponse("settings.html", {
        "request": request, "channels": channels, "formula": formula,
    })


@app.post("/settings/{channel_id}")
def update_settings(channel_id: str, viral_score_min: float = Form(...),
                     quality_score_min: float = Form(...), videos_per_day: int = Form(...),
                     games: str = Form(...)):
    channels = get_channels()
    if channel_id not in channels:
        return RedirectResponse("/settings", status_code=303)
    channels[channel_id]["viral_score_min"] = viral_score_min
    channels[channel_id]["quality_score_min"] = quality_score_min
    channels[channel_id]["videos_per_day"] = videos_per_day
    channels[channel_id]["games"] = [g.strip() for g in games.split(",") if g.strip()]
    save_channels(channels)
    stop_scheduler()
    start_scheduler()
    return RedirectResponse("/settings", status_code=303)


@app.get("/analytics")
def analytics_page(request: Request):
    with get_conn() as conn:
        from core.db import analytics_join_videos
        rows = analytics_join_videos(conn, since_days=90)
    from learning.feedback_loop import _group_stats
    game_stats = _group_stats(rows, "game") if rows else {}
    format_stats = _group_stats(rows, "format") if rows else {}
    return templates.TemplateResponse("analytics.html", {
        "request": request, "rows": rows, "game_stats": game_stats, "format_stats": format_stats,
    })


@app.post("/analytics/run_learning")
def run_learning_now():
    with get_conn() as conn:
        enqueue_job(conn, "system", "run_learning_loop", {})
    return RedirectResponse("/analytics", status_code=303)
