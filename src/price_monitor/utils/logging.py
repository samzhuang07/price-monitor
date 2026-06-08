"""Structured logging setup with file rotation and Rich console output."""

from __future__ import annotations

import logging
import sys
from logging.handlers import RotatingFileHandler
from pathlib import Path

from rich.console import Console
from rich.logging import RichHandler


def setup_logging(
    log_level: str = "INFO",
    log_file: str | Path = "logs/price_monitor.log",
    max_bytes: int = 10_485_760,
    backup_count: int = 5,
) -> None:
    """Configure root logger with rotating file handler and Rich console handler."""

    log_file = Path(log_file)
    log_file.parent.mkdir(parents=True, exist_ok=True)

    level = getattr(logging, log_level.upper(), logging.INFO)

    root = logging.getLogger()
    root.setLevel(level)
    root.handlers.clear()

    # File handler – JSON-like structured format for machine parsing
    file_handler = RotatingFileHandler(
        str(log_file), maxBytes=max_bytes, backupCount=backup_count, encoding="utf-8"
    )
    file_handler.setLevel(level)
    file_handler.setFormatter(
        logging.Formatter(
            '{"time": "%(asctime)s", "level": "%(levelname)s", '
            '"logger": "%(name)s", "message": "%(message)s"}',
            datefmt="%Y-%m-%dT%H:%M:%S",
        )
    )
    root.addHandler(file_handler)

    # Console handler – Rich for readability
    console = Console(file=sys.stderr, width=160)
    rich_handler = RichHandler(
        console=console, rich_tracebacks=True, show_time=True, show_path=False
    )
    rich_handler.setLevel(level)
    root.addHandler(rich_handler)

    # Quiet down noisy libraries
    for lib in ("httpx", "httpcore", "asyncio", "playwright", "urllib3"):
        logging.getLogger(lib).setLevel(logging.WARNING)
