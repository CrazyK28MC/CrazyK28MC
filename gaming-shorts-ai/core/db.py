"""SQLite persistence layer. One file, WAL mode, plain sqlite3 (no ORM --
this project's write volume is a handful of rows per video, an ORM buys
nothing but indirection).

Tables:
  ideas        -- raw + scored concepts from research/ideation
  scripts      -- generated scripts tied to an idea
  videos       -- one row per produced short, tracks pipeline stage + files
  jobs         -- the dashboard-facing job queue ("produce 1 video for channel X")
  analytics    -- per-video performance snapshots over time
  ab_variants  -- hook/title/script variants generated for a video, with outcome
"""
from __future__ import annotations

import json
import sqlite3
import time
from contextlib import contextmanager
from pathlib import Path
from typing import Any, Iterator, Optional

from core.config import get_config, resolve_path

SCHEMA = """
CREATE TABLE IF NOT EXISTS ideas (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    channel_id TEXT NOT NULL,
    game TEXT NOT NULL,
    format TEXT NOT NULL,
    title_concept TEXT NOT NULL,
    hook TEXT NOT NULL,
    setup TEXT NOT NULL,
    escalation TEXT NOT NULL,
    surprise TEXT NOT NULL,
    payoff TEXT NOT NULL,
    source_signals TEXT NOT NULL,       -- json: list of trend signals that produced this idea
    viral_score REAL NOT NULL,
    viral_score_breakdown TEXT NOT NULL, -- json
    status TEXT NOT NULL DEFAULT 'scored', -- scored | rejected | promoted
    created_at REAL NOT NULL
);

CREATE TABLE IF NOT EXISTS scripts (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    idea_id INTEGER NOT NULL REFERENCES ideas(id),
    beats_json TEXT NOT NULL,     -- json list of {beat, text, start_pct, end_pct}
    full_narration TEXT NOT NULL,
    est_duration_seconds REAL NOT NULL,
    created_at REAL NOT NULL
);

CREATE TABLE IF NOT EXISTS videos (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    channel_id TEXT NOT NULL,
    idea_id INTEGER NOT NULL REFERENCES ideas(id),
    script_id INTEGER NOT NULL REFERENCES scripts(id),
    stage TEXT NOT NULL DEFAULT 'queued',
        -- queued|voiceover|footage|assembling|qc|metadata|ready|uploading|
        -- uploaded|failed|rejected_qc
    voiceover_path TEXT,
    render_path TEXT,
    thumbnail_path TEXT,
    title TEXT,
    description TEXT,
    hashtags TEXT,               -- json list
    quality_score REAL,
    quality_breakdown TEXT,      -- json
    youtube_video_id TEXT,
    scheduled_publish_at REAL,
    error TEXT,
    game TEXT NOT NULL,
    format TEXT NOT NULL,
    created_at REAL NOT NULL,
    updated_at REAL NOT NULL
);

CREATE TABLE IF NOT EXISTS jobs (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    channel_id TEXT NOT NULL,
    job_type TEXT NOT NULL,       -- 'produce_video' | 'run_research' | 'run_learning_loop'
    status TEXT NOT NULL DEFAULT 'pending', -- pending|running|done|failed|cancelled
    payload TEXT,                 -- json
    result TEXT,                  -- json
    video_id INTEGER REFERENCES videos(id),
    log TEXT NOT NULL DEFAULT '',
    created_at REAL NOT NULL,
    started_at REAL,
    finished_at REAL
);

CREATE TABLE IF NOT EXISTS analytics (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    video_id INTEGER NOT NULL REFERENCES videos(id),
    youtube_video_id TEXT NOT NULL,
    polled_at REAL NOT NULL,
    views INTEGER,
    avg_view_duration_seconds REAL,
    avg_view_percentage REAL,
    likes INTEGER,
    comments INTEGER,
    shares INTEGER,
    subscribers_gained INTEGER,
    swiped_away_pct REAL,
    traffic_source_json TEXT
);

CREATE TABLE IF NOT EXISTS ab_variants (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    video_id INTEGER NOT NULL REFERENCES videos(id),
    variant_type TEXT NOT NULL,   -- 'title' | 'hook'
    variant_text TEXT NOT NULL,
    predicted_score REAL,
    chosen INTEGER NOT NULL DEFAULT 0,
    created_at REAL NOT NULL
);

CREATE TABLE IF NOT EXISTS settings (
    key TEXT PRIMARY KEY,
    value TEXT NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_ideas_channel ON ideas(channel_id);
CREATE INDEX IF NOT EXISTS idx_videos_channel_stage ON videos(channel_id, stage);
CREATE INDEX IF NOT EXISTS idx_jobs_status ON jobs(status);
CREATE INDEX IF NOT EXISTS idx_analytics_video ON analytics(video_id);
"""


def _db_path() -> Path:
    return resolve_path(get_config()["paths"]["db"])


@contextmanager
def get_conn() -> Iterator[sqlite3.Connection]:
    path = _db_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(path, timeout=30)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA journal_mode=WAL;")
    conn.execute("PRAGMA foreign_keys=ON;")
    try:
        yield conn
        conn.commit()
    finally:
        conn.close()


def init_db() -> None:
    with get_conn() as conn:
        conn.executescript(SCHEMA)


def now() -> float:
    return time.time()


def dumps(obj: Any) -> str:
    return json.dumps(obj, ensure_ascii=False)


def loads(s: Optional[str], default: Any = None) -> Any:
    if not s:
        return default
    return json.loads(s)


# ---------------------------------------------------------------------------
# ideas
# ---------------------------------------------------------------------------

def insert_idea(conn: sqlite3.Connection, **kw) -> int:
    kw["source_signals"] = dumps(kw.get("source_signals", []))
    kw["viral_score_breakdown"] = dumps(kw.get("viral_score_breakdown", {}))
    kw["created_at"] = now()
    cols = ", ".join(kw)
    placeholders = ", ".join(f":{k}" for k in kw)
    cur = conn.execute(f"INSERT INTO ideas ({cols}) VALUES ({placeholders})", kw)
    return cur.lastrowid


def get_idea(conn: sqlite3.Connection, idea_id: int) -> Optional[sqlite3.Row]:
    return conn.execute("SELECT * FROM ideas WHERE id=?", (idea_id,)).fetchone()


def top_ideas(conn: sqlite3.Connection, channel_id: str, min_score: float, limit: int = 20):
    return conn.execute(
        "SELECT * FROM ideas WHERE channel_id=? AND viral_score>=? AND status='scored' "
        "ORDER BY viral_score DESC LIMIT ?",
        (channel_id, min_score, limit),
    ).fetchall()


# ---------------------------------------------------------------------------
# scripts
# ---------------------------------------------------------------------------

def insert_script(conn: sqlite3.Connection, idea_id: int, beats: list,
                   full_narration: str, est_duration_seconds: float) -> int:
    cur = conn.execute(
        "INSERT INTO scripts (idea_id, beats_json, full_narration, "
        "est_duration_seconds, created_at) VALUES (?,?,?,?,?)",
        (idea_id, dumps(beats), full_narration, est_duration_seconds, now()),
    )
    return cur.lastrowid


# ---------------------------------------------------------------------------
# videos
# ---------------------------------------------------------------------------

def insert_video(conn: sqlite3.Connection, channel_id: str, idea_id: int,
                  script_id: int, game: str, format: str) -> int:
    ts = now()
    cur = conn.execute(
        "INSERT INTO videos (channel_id, idea_id, script_id, game, format, "
        "created_at, updated_at) VALUES (?,?,?,?,?,?,?)",
        (channel_id, idea_id, script_id, game, format, ts, ts),
    )
    return cur.lastrowid


def update_video(conn: sqlite3.Connection, video_id: int, **fields) -> None:
    if "hashtags" in fields and isinstance(fields["hashtags"], list):
        fields["hashtags"] = dumps(fields["hashtags"])
    if "quality_breakdown" in fields and isinstance(fields["quality_breakdown"], dict):
        fields["quality_breakdown"] = dumps(fields["quality_breakdown"])
    fields["updated_at"] = now()
    set_clause = ", ".join(f"{k}=:{k}" for k in fields)
    fields["id"] = video_id
    conn.execute(f"UPDATE videos SET {set_clause} WHERE id=:id", fields)


def get_video(conn: sqlite3.Connection, video_id: int) -> Optional[sqlite3.Row]:
    return conn.execute("SELECT * FROM videos WHERE id=?", (video_id,)).fetchone()


def list_videos(conn: sqlite3.Connection, channel_id: Optional[str] = None,
                 stage: Optional[str] = None, limit: int = 50):
    q = "SELECT * FROM videos WHERE 1=1"
    args: list = []
    if channel_id:
        q += " AND channel_id=?"
        args.append(channel_id)
    if stage:
        q += " AND stage=?"
        args.append(stage)
    q += " ORDER BY created_at DESC LIMIT ?"
    args.append(limit)
    return conn.execute(q, args).fetchall()


# ---------------------------------------------------------------------------
# jobs
# ---------------------------------------------------------------------------

def enqueue_job(conn: sqlite3.Connection, channel_id: str, job_type: str, payload: dict) -> int:
    cur = conn.execute(
        "INSERT INTO jobs (channel_id, job_type, payload, created_at) VALUES (?,?,?,?)",
        (channel_id, job_type, dumps(payload), now()),
    )
    return cur.lastrowid


def next_pending_job(conn: sqlite3.Connection) -> Optional[sqlite3.Row]:
    return conn.execute(
        "SELECT * FROM jobs WHERE status='pending' ORDER BY created_at ASC LIMIT 1"
    ).fetchone()


def update_job(conn: sqlite3.Connection, job_id: int, **fields) -> None:
    if "payload" in fields and isinstance(fields["payload"], dict):
        fields["payload"] = dumps(fields["payload"])
    if "result" in fields and isinstance(fields["result"], dict):
        fields["result"] = dumps(fields["result"])
    set_clause = ", ".join(f"{k}=:{k}" for k in fields)
    fields["id"] = job_id
    conn.execute(f"UPDATE jobs SET {set_clause} WHERE id=:id", fields)


def append_job_log(conn: sqlite3.Connection, job_id: int, line: str) -> None:
    row = conn.execute("SELECT log FROM jobs WHERE id=?", (job_id,)).fetchone()
    existing = row["log"] if row else ""
    conn.execute(
        "UPDATE jobs SET log=? WHERE id=?",
        (existing + f"[{time.strftime('%H:%M:%S')}] {line}\n", job_id),
    )


def list_jobs(conn: sqlite3.Connection, limit: int = 50):
    return conn.execute("SELECT * FROM jobs ORDER BY created_at DESC LIMIT ?", (limit,)).fetchall()


# ---------------------------------------------------------------------------
# analytics
# ---------------------------------------------------------------------------

def insert_analytics(conn: sqlite3.Connection, video_id: int, youtube_video_id: str, **metrics) -> int:
    metrics["traffic_source_json"] = dumps(metrics.get("traffic_source_json", {}))
    cur = conn.execute(
        "INSERT INTO analytics (video_id, youtube_video_id, polled_at, views, "
        "avg_view_duration_seconds, avg_view_percentage, likes, comments, shares, "
        "subscribers_gained, swiped_away_pct, traffic_source_json) VALUES "
        "(?,?,?,?,?,?,?,?,?,?,?,?)",
        (
            video_id, youtube_video_id, now(),
            metrics.get("views"), metrics.get("avg_view_duration_seconds"),
            metrics.get("avg_view_percentage"), metrics.get("likes"),
            metrics.get("comments"), metrics.get("shares"),
            metrics.get("subscribers_gained"), metrics.get("swiped_away_pct"),
            metrics["traffic_source_json"],
        ),
    )
    return cur.lastrowid


def latest_analytics_for_video(conn: sqlite3.Connection, video_id: int):
    return conn.execute(
        "SELECT * FROM analytics WHERE video_id=? ORDER BY polled_at DESC LIMIT 1",
        (video_id,),
    ).fetchone()


def analytics_join_videos(conn: sqlite3.Connection, since_days: int = 90):
    cutoff = now() - since_days * 86400
    return conn.execute(
        """
        SELECT v.id as video_id, v.game, v.format, v.title, a.views,
               a.avg_view_percentage, a.avg_view_duration_seconds, a.likes,
               a.comments, a.shares, a.subscribers_gained
        FROM videos v
        JOIN analytics a ON a.video_id = v.id
        WHERE a.polled_at >= ?
        AND a.id IN (SELECT MAX(id) FROM analytics GROUP BY video_id)
        """,
        (cutoff,),
    ).fetchall()


# ---------------------------------------------------------------------------
# settings (dashboard-editable runtime knobs, separate from static yaml)
# ---------------------------------------------------------------------------

def set_setting(conn: sqlite3.Connection, key: str, value: Any) -> None:
    conn.execute(
        "INSERT INTO settings (key, value) VALUES (?, ?) "
        "ON CONFLICT(key) DO UPDATE SET value=excluded.value",
        (key, json.dumps(value)),
    )


def get_setting(conn: sqlite3.Connection, key: str, default: Any = None) -> Any:
    row = conn.execute("SELECT value FROM settings WHERE key=?", (key,)).fetchone()
    return json.loads(row["value"]) if row else default
