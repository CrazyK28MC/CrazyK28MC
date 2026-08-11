#!/usr/bin/env python3
"""CLI entrypoint. Everything the dashboard can do is also available here,
so you can run this fully headless (e.g. from a scheduled task / cron) with
no browser at all.

Examples:
  python scripts/run.py init
  python scripts/run.py auth --channel main
  python scripts/run.py produce --channel main
  python scripts/run.py produce --channel main --game Minecraft --no-publish
  python scripts/run.py research --games Minecraft Roblox
  python scripts/run.py learn
  python scripts/run.py doctor
"""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from core.config import get_channels  # noqa: E402
from core.db import init_db  # noqa: E402
from core.logging_setup import get_logger  # noqa: E402

log = get_logger("cli")


def cmd_init(_args) -> None:
    init_db()
    print("Database initialized at data/factory.db")


def cmd_auth(args) -> None:
    from publishing.youtube_auth import run_interactive_auth
    run_interactive_auth(args.channel)


def cmd_produce(args) -> None:
    from orchestrator.pipeline import produce_video, PipelineError
    try:
        result = produce_video(args.channel, game=args.game, publish=not args.no_publish,
                                progress=lambda m: print(f"  -> {m}"))
        print(f"Done: {result.message}")
    except PipelineError as e:
        print(f"No video produced: {e}")
        sys.exit(2)


def cmd_research(args) -> None:
    from research.trend_aggregator import gather_all
    results = gather_all(args.games, include_wildcard=True, use_cache=False)
    for r in results:
        print(f"\n=== {r['game'] or 'wildcard'} ===")
        print(f"  YouTube signals: {len(r['youtube'])}, Reddit: {len(r['reddit'])}, "
              f"Google Trends: {len(r['google_trends'])}")


def cmd_learn(_args) -> None:
    from learning.feedback_loop import run_learning_pass
    report = run_learning_pass()
    for note in report.notes:
        print(f"  - {note}")


def cmd_doctor(_args) -> None:
    """Checks that the local dependencies this system needs are actually
    reachable, and prints exactly what's missing -- this is the fastest way
    to find out why a pipeline run failed."""
    import shutil

    print("Checking environment...")
    checks = []

    checks.append(("ffmpeg", shutil.which("ffmpeg") is not None))
    checks.append(("ffprobe", shutil.which("ffprobe") is not None))

    try:
        from core.llm import is_available as ollama_available
        checks.append(("Ollama server reachable", ollama_available()))
    except Exception:
        checks.append(("Ollama server reachable", False))

    try:
        from voiceover import tts_kokoro, tts_piper
        checks.append(("Kokoro TTS ready", tts_kokoro.is_available()))
        checks.append(("Piper TTS ready (fallback)", tts_piper.is_available()))
    except Exception:
        checks.append(("TTS engines", False))

    from gameplay.footage_library import footage_count_by_game
    counts = footage_count_by_game()
    checks.append((f"Gameplay footage present ({sum(counts.values())} clips across "
                    f"{len(counts)} games)", bool(counts)))

    for channel_id in get_channels():
        from publishing.youtube_auth import _token_path
        checks.append((f"YouTube OAuth token for channel '{channel_id}'", _token_path(channel_id).exists()))

    ok_all = True
    for name, ok in checks:
        symbol = "OK " if ok else "MISSING"
        print(f"  [{symbol}] {name}")
        ok_all = ok_all and ok

    print("\nAll checks passed." if ok_all else
          "\nSome checks failed -- see INSTALL.md for the corresponding setup step.")


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Gaming Shorts AI Factory CLI")
    sub = parser.add_subparsers(dest="command", required=True)

    sub.add_parser("init", help="Initialize the SQLite database").set_defaults(func=cmd_init)

    p_auth = sub.add_parser("auth", help="Run YouTube OAuth for a channel")
    p_auth.add_argument("--channel", required=True)
    p_auth.set_defaults(func=cmd_auth)

    p_produce = sub.add_parser("produce", help="Produce one video end-to-end")
    p_produce.add_argument("--channel", required=True)
    p_produce.add_argument("--game", default=None)
    p_produce.add_argument("--no-publish", action="store_true", help="Render only, skip upload")
    p_produce.set_defaults(func=cmd_produce)

    p_research = sub.add_parser("research", help="Refresh trend signals for given games")
    p_research.add_argument("--games", nargs="+", required=True)
    p_research.set_defaults(func=cmd_research)

    sub.add_parser("learn", help="Run one learning-loop pass now").set_defaults(func=cmd_learn)
    sub.add_parser("doctor", help="Check that local dependencies are installed/reachable").set_defaults(func=cmd_doctor)

    return parser


def main() -> None:
    parser = build_parser()
    args = parser.parse_args()
    args.func(args)


if __name__ == "__main__":
    main()
