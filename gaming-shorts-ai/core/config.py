"""Central config loader. Reads config/*.yaml once, merges env overrides."""
from __future__ import annotations

import functools
import os
from pathlib import Path
from typing import Any

import yaml
from dotenv import load_dotenv

REPO_ROOT = Path(__file__).resolve().parent.parent
CONFIG_DIR = REPO_ROOT / "config"

load_dotenv(REPO_ROOT / ".env")


def _load_yaml(name: str) -> dict:
    path = CONFIG_DIR / name
    if not path.exists():
        raise FileNotFoundError(f"Missing config file: {path}")
    with open(path, "r", encoding="utf-8") as f:
        return yaml.safe_load(f) or {}


@functools.lru_cache(maxsize=1)
def get_config() -> dict:
    return _load_yaml("config.yaml")


@functools.lru_cache(maxsize=1)
def get_channels() -> dict:
    return _load_yaml("channels.yaml")["channels"]


@functools.lru_cache(maxsize=1)
def get_games() -> dict:
    return _load_yaml("games.yaml")


def get_formula(fresh: bool = False) -> dict:
    """Not cached by default -- the learning loop rewrites this file, and
    every pipeline run should see the latest weights."""
    return _load_yaml("formula.yaml")


def save_formula(formula: dict) -> None:
    path = CONFIG_DIR / "formula.yaml"
    with open(path, "w", encoding="utf-8") as f:
        yaml.safe_dump(formula, f, sort_keys=False, allow_unicode=True)


def save_channels(channels: dict) -> None:
    path = CONFIG_DIR / "channels.yaml"
    with open(path, "w", encoding="utf-8") as f:
        yaml.safe_dump({"channels": channels}, f, sort_keys=False, allow_unicode=True)
    get_channels.cache_clear()


def get_channel(channel_id: str) -> dict:
    channels = get_channels()
    if channel_id not in channels:
        raise KeyError(f"Unknown channel '{channel_id}'. Known: {list(channels)}")
    return channels[channel_id]


def resolve_path(relative: str) -> Path:
    p = Path(relative)
    return p if p.is_absolute() else REPO_ROOT / p


def env(key: str, default: Any = None, required: bool = False) -> Any:
    val = os.environ.get(key, default)
    if required and not val:
        raise RuntimeError(
            f"Required environment variable '{key}' is not set. "
            f"Copy .env.example to .env and fill it in."
        )
    return val


def clear_caches() -> None:
    get_config.cache_clear()
    get_channels.cache_clear()
    get_games.cache_clear()
