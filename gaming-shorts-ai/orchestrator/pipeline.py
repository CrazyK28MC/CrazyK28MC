"""End-to-end pipeline for producing ONE video for ONE channel:

trend research -> idea gen -> viral score gate -> script -> voiceover ->
gameplay selection -> assembly (fx/captions/sfx/music) -> quality gate ->
metadata/thumbnail -> upload (scheduled) -> (analytics/learning happen
later, on their own schedule -- see scheduler.py)

Every stage updates the `videos` row's `stage` field so the dashboard can
show live progress, and every stage's failure is caught, logged to the
video's `error` field, and re-raised so job_queue.py can mark the job
failed -- nothing fails silently.
"""
from __future__ import annotations

import random
from dataclasses import dataclass
from pathlib import Path
from typing import Callable, Optional

from core.config import get_channel, get_config, get_formula, resolve_path
from core.db import (get_conn, get_video, insert_idea, insert_script,
                       insert_video, loads, top_ideas, update_video)
from core.logging_setup import get_logger
from editing import assembler, captions, quality_control, sound_design
from gameplay.clip_selector import InsufficientFootageError, select_clips
from ideation.concept_generator import generate_concepts
from learning.ab_testing import pick_title_variant, record_variants
from metadata.metadata_generator import generate_metadata
from research.trend_aggregator import gather_signals_for_game
from research.viral_scorer import score_concept
from scripting.script_generator import generate_script
from thumbnail.thumbnail_generator import generate_thumbnail
from voiceover.voiceover_pipeline import produce_voiceover

log = get_logger("orchestrator.pipeline")

ProgressFn = Callable[[str], None]


class PipelineError(RuntimeError):
    pass


@dataclass
class PipelineResult:
    video_id: int
    stage: str
    render_path: Optional[Path] = None
    youtube_video_id: Optional[str] = None
    quality_score: Optional[float] = None
    message: str = ""


def _noop_progress(_msg: str) -> None:
    return


def choose_game(channel_cfg: dict) -> str:
    formula = get_formula()
    mults = formula.get("game_performance_multiplier", {})
    games = channel_cfg["games"]
    weights = [max(mults.get(g, 1.0), 0.1) for g in games]
    return random.choices(games, weights=weights, k=1)[0]


def _recent_hooks(channel_id: str, limit: int = 30) -> list[str]:
    with get_conn() as conn:
        rows = conn.execute(
            "SELECT hook FROM ideas WHERE channel_id=? ORDER BY created_at DESC LIMIT ?",
            (channel_id, limit),
        ).fetchall()
    return [r["hook"] for r in rows]


def generate_and_score_ideas(channel_id: str, game: Optional[str] = None) -> list[dict]:
    channel_cfg = get_channel(channel_id)
    game = game or choose_game(channel_cfg)
    signals = gather_signals_for_game(game)
    concepts = generate_concepts(game, signals, n=4)
    recent_hooks = _recent_hooks(channel_id)

    scored = []
    with get_conn() as conn:
        for concept in concepts:
            breakdown = score_concept(concept, signals, recent_hooks=recent_hooks)
            idea_id = insert_idea(
                conn, channel_id=channel_id, game=concept["game"], format=concept["format"],
                title_concept=concept["title_concept"], hook=concept["hook"], setup=concept["setup"],
                escalation=concept["escalation"], surprise=concept["surprise"], payoff=concept["payoff"],
                source_signals=[s.get("term") or s.get("subreddit") for s in
                                signals.get("youtube", []) + signals.get("reddit", [])],
                viral_score=breakdown.total, viral_score_breakdown=breakdown.__dict__,
            )
            scored.append({"idea_id": idea_id, "score": breakdown.total, **concept})
    return sorted(scored, key=lambda x: x["score"], reverse=True)


def produce_video(channel_id: str, game: Optional[str] = None,
                   progress: ProgressFn = _noop_progress,
                   publish: bool = True) -> PipelineResult:
    channel_cfg = get_channel(channel_id)
    cfg = get_config()
    viral_min = channel_cfg.get("viral_score_min", cfg["scoring"]["viral_score_min_default"])
    quality_min = channel_cfg.get("quality_score_min", cfg["scoring"]["quality_score_min_default"])

    progress("Researching trends + generating ideas...")
    ranked = generate_and_score_ideas(channel_id, game=game)
    qualified = [i for i in ranked if i["score"] >= viral_min]
    if not qualified:
        best = ranked[0]["score"] if ranked else 0
        raise PipelineError(
            f"No concept met VIRAL_SCORE_MIN={viral_min} this run (best was {best}). "
            f"No video produced -- this is expected behavior, not a bug; try again "
            f"later or lower the threshold from the dashboard."
        )
    idea = qualified[0]
    progress(f"Selected idea (score {idea['score']}): {idea['hook']}")

    with get_conn() as conn:
        beats, full_narration, est_duration = generate_script(idea)
        script_id = insert_script(
            conn, idea_id=idea["idea_id"],
            beats=[b.__dict__ for b in beats], full_narration=full_narration,
            est_duration_seconds=est_duration,
        )
        video_id = insert_video(
            conn, channel_id=channel_id, idea_id=idea["idea_id"], script_id=script_id,
            game=idea["game"], format=idea["format"],
        )

    tmp_dir = resolve_path(cfg["paths"]["tmp_dir"]) / f"video_{video_id}"
    tmp_dir.mkdir(parents=True, exist_ok=True)

    try:
        progress("Generating voiceover...")
        with get_conn() as conn:
            update_video(conn, video_id, stage="voiceover")
        voiceover = produce_voiceover(
            full_narration, tmp_dir / "narration.wav",
            voice=channel_cfg["voice"], speed=channel_cfg.get("speaking_rate", 1.0),
        )

        progress("Selecting gameplay footage...")
        with get_conn() as conn:
            update_video(conn, video_id, stage="footage")
        clips = select_clips(idea["game"], beats, voiceover.duration_seconds)

        progress("Building captions + sound design...")
        ass_path = tmp_dir / "captions.ass"
        captions.write_ass_file(voiceover.words, ass_path)
        caption_chunks = captions.group_words(voiceover.words)
        timeline = assembler.resolve_timeline(clips)
        sound_events = sound_design.build_sound_plan(idea["format"], timeline)

        progress("Rendering final video (this can take a while)...")
        with get_conn() as conn:
            update_video(conn, video_id, stage="assembling")
        render_dir = resolve_path(cfg["paths"]["renders_dir"])
        render_path = render_dir / f"video_{video_id}.mp4"
        assembler.assemble_video(clips, voiceover, sound_events, ass_path, render_path)

        progress("Running quality control...")
        with get_conn() as conn:
            update_video(conn, video_id, stage="qc")
        qc = quality_control.run_quality_control(
            render_path, ass_path, clips, caption_chunks, full_narration,
            min_score_override=quality_min,
        )
        with get_conn() as conn:
            update_video(conn, video_id, quality_score=qc.score,
                          quality_breakdown={"issues": [i.__dict__ for i in qc.issues],
                                              **qc.breakdown})

        if not qc.passed:
            with get_conn() as conn:
                update_video(conn, video_id, stage="rejected_qc",
                              error=f"QC score {qc.score} below threshold {quality_min}")
            return PipelineResult(video_id=video_id, stage="rejected_qc", render_path=render_path,
                                   quality_score=qc.score,
                                   message=f"Rejected by quality control (score {qc.score}/100).")

        progress("Generating metadata + thumbnail...")
        with get_conn() as conn:
            update_video(conn, video_id, stage="metadata")
        meta = generate_metadata(idea["game"], idea["format"], idea["hook"], idea["payoff"])
        chosen_title = pick_title_variant(meta.title_variants)
        with get_conn() as conn:
            record_variants(conn, video_id, "title", meta.title_variants, chosen_title)

        best_beat = max(clips, key=lambda c: c.highlight_score)
        best_ts = next((t.start for t, c in zip(timeline, clips) if c is best_beat), 0.0)
        thumb_path = generate_thumbnail(
            render_path, best_ts, idea["hook"], render_dir,
            accent_color=channel_cfg.get("branding", {}).get("accent_color", "#FFD600"),
        )

        with get_conn() as conn:
            update_video(conn, video_id, stage="ready", render_path=str(render_path),
                          thumbnail_path=str(thumb_path), title=chosen_title,
                          description=meta.description, hashtags=meta.hashtags)

        if not publish:
            return PipelineResult(video_id=video_id, stage="ready", render_path=render_path,
                                   quality_score=qc.score, message="Render ready, upload skipped (dry run).")

        progress("Uploading to YouTube...")
        result = _publish(channel_id, video_id, render_path, chosen_title, meta.description,
                           meta.hashtags, thumb_path, channel_cfg)
        return result

    except Exception as e:
        log.exception("Pipeline failed for video_id=%s", video_id)
        with get_conn() as conn:
            update_video(conn, video_id, stage="failed", error=str(e))
        raise


def publish_existing(video_id: int, progress: ProgressFn = _noop_progress) -> PipelineResult:
    """Publishes a video that was rendered with publish=False and is
    sitting at stage='ready', pending manual approval from the dashboard."""
    with get_conn() as conn:
        row = get_video(conn, video_id)
    if row is None:
        raise PipelineError(f"No video with id {video_id}")
    if row["stage"] != "ready":
        raise PipelineError(f"Video {video_id} is in stage '{row['stage']}', not 'ready' -- cannot publish.")

    channel_cfg = get_channel(row["channel_id"])
    progress("Uploading to YouTube...")
    thumb_path = Path(row["thumbnail_path"]) if row["thumbnail_path"] else None
    return _publish(row["channel_id"], video_id, Path(row["render_path"]), row["title"],
                     row["description"], loads(row["hashtags"], []), thumb_path, channel_cfg)


def _publish(channel_id: str, video_id: int, render_path: Path, title: str, description: str,
             hashtags: list[str], thumb_path: Path, channel_cfg: dict) -> PipelineResult:
    from orchestrator.scheduler import next_scheduled_slot_iso
    from publishing.youtube_uploader import upload_short

    with get_conn() as conn:
        update_video(conn, video_id, stage="uploading")

    publish_at = next_scheduled_slot_iso(channel_cfg)
    upload = upload_short(
        channel_id, render_path, title, description, hashtags,
        publish_at_iso=publish_at, thumbnail_path=thumb_path,
    )
    with get_conn() as conn:
        update_video(conn, video_id, stage="uploaded", youtube_video_id=upload.youtube_video_id,
                      scheduled_publish_at=None)
    return PipelineResult(video_id=video_id, stage="uploaded", render_path=render_path,
                           youtube_video_id=upload.youtube_video_id,
                           message=f"Uploaded: {upload.url}" + (f" (scheduled {publish_at})" if publish_at else ""))
