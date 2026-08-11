"""Scans gameplay_footage/<Game>/*.mp4 (your own recorded/licensed clips)
and maintains a per-file analysis cache so the (somewhat expensive) CV pass
only reruns on new or changed files.
"""
from __future__ import annotations

import hashlib
import json
import time
from dataclasses import dataclass, field
from pathlib import Path

from core.config import get_config, resolve_path
from core.logging_setup import get_logger

log = get_logger("gameplay.footage_library")

VIDEO_EXTENSIONS = {".mp4", ".mov", ".mkv", ".webm"}


@dataclass
class FootageFile:
    path: Path
    game: str
    size_bytes: int
    mtime: float
    file_hash: str


def _gameplay_root() -> Path:
    return resolve_path(get_config()["paths"]["gameplay_root"])


def _cache_path() -> Path:
    p = resolve_path("data/footage_cache.json")
    p.parent.mkdir(parents=True, exist_ok=True)
    return p


def _quick_hash(path: Path) -> str:
    """Hash file size + mtime + first/last 64KB -- fast fingerprint, not a
    full-file hash, since these files can be gigabytes."""
    h = hashlib.md5()
    stat = path.stat()
    h.update(str(stat.st_size).encode())
    h.update(str(int(stat.st_mtime)).encode())
    with open(path, "rb") as f:
        h.update(f.read(65536))
        if stat.st_size > 65536:
            f.seek(-65536, 2)
            h.update(f.read(65536))
    return h.hexdigest()


def list_footage(game: str | None = None) -> list[FootageFile]:
    root = _gameplay_root()
    if not root.exists():
        log.warning("Gameplay footage root %s does not exist yet.", root)
        return []

    files: list[FootageFile] = []
    game_dirs = [root / game] if game else [d for d in root.iterdir() if d.is_dir()]
    for game_dir in game_dirs:
        if not game_dir.exists():
            continue
        for f in sorted(game_dir.rglob("*")):
            if f.is_file() and f.suffix.lower() in VIDEO_EXTENSIONS:
                stat = f.stat()
                files.append(FootageFile(
                    path=f, game=game_dir.name, size_bytes=stat.st_size,
                    mtime=stat.st_mtime, file_hash=_quick_hash(f),
                ))
    return files


def load_cache() -> dict:
    path = _cache_path()
    if not path.exists():
        return {}
    try:
        return json.loads(path.read_text())
    except Exception:
        return {}


def save_cache(cache: dict) -> None:
    _cache_path().write_text(json.dumps(cache, indent=2))


def needs_analysis(file: FootageFile, cache: dict) -> bool:
    entry = cache.get(str(file.path))
    return entry is None or entry.get("file_hash") != file.file_hash


def footage_count_by_game() -> dict[str, int]:
    counts: dict[str, int] = {}
    for f in list_footage():
        counts[f.game] = counts.get(f.game, 0) + 1
    return counts
