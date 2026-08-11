"""Shared logging setup: console + rotating file, one file per day."""
from __future__ import annotations

import logging
import sys
from logging.handlers import TimedRotatingFileHandler
from pathlib import Path

from core.config import get_config, resolve_path

_CONFIGURED = False


def setup_logging(name: str = "gaming_shorts_ai") -> logging.Logger:
    global _CONFIGURED
    logger = logging.getLogger(name)
    if _CONFIGURED:
        return logger

    logs_dir = resolve_path(get_config()["paths"]["logs_dir"])
    logs_dir.mkdir(parents=True, exist_ok=True)

    logger.setLevel(logging.INFO)
    fmt = logging.Formatter(
        "%(asctime)s | %(levelname)-7s | %(name)s | %(message)s",
        datefmt="%Y-%m-%d %H:%M:%S",
    )

    console = logging.StreamHandler(sys.stdout)
    console.setFormatter(fmt)
    logger.addHandler(console)

    file_handler = TimedRotatingFileHandler(
        logs_dir / "factory.log", when="midnight", backupCount=14, encoding="utf-8"
    )
    file_handler.setFormatter(fmt)
    logger.addHandler(file_handler)

    _CONFIGURED = True
    return logger


def get_logger(module_name: str) -> logging.Logger:
    setup_logging()
    return logging.getLogger(f"gaming_shorts_ai.{module_name}")
