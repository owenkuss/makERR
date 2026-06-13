"""Structured JSON-line logging configuration for the makERR pipeline."""

from __future__ import annotations

import json
import logging
import traceback
from datetime import datetime, timezone
from typing import Any


class _JsonLineFormatter(logging.Formatter):
    """Emit each log record as a single JSON line."""

    def format(self, record: logging.LogRecord) -> str:
        payload: dict[str, Any] = {
            "ts": datetime.fromtimestamp(record.created, tz=timezone.utc).isoformat(),
            "level": record.levelname,
            "logger": record.name,
            "message": record.getMessage(),
        }
        if record.exc_info:
            payload["exc"] = self.formatException(record.exc_info)
        # Merge any extra fields attached to the record
        for key, value in record.__dict__.items():
            if key not in {
                "args", "asctime", "created", "exc_info", "exc_text",
                "filename", "funcName", "id", "levelname", "levelno",
                "lineno", "message", "module", "msecs", "msg", "name",
                "pathname", "process", "processName", "relativeCreated",
                "stack_info", "thread", "threadName", "taskName",
            }:
                payload[key] = value
        return json.dumps(payload, default=str)


# Logger names used across the pipeline
LOGGERS = [
    "makerr.screener",
    "makerr.dcf",
    "makerr.data.bloomberg",
    "makerr.data.yfinance",
    "makerr.report",
]


def configure_logging(level: int = logging.DEBUG) -> None:
    """Attach a JSON-line handler to every makerr logger.

    Call once at application startup (e.g., from the UI entry point).
    """
    formatter = _JsonLineFormatter()
    handler = logging.StreamHandler()
    handler.setFormatter(formatter)

    for name in LOGGERS:
        logger = logging.getLogger(name)
        if not logger.handlers:
            logger.addHandler(handler)
        logger.setLevel(level)
        # Prevent double-logging via the root logger
        logger.propagate = False


def get_logger(name: str) -> logging.Logger:
    """Return a named logger from the makerr hierarchy."""
    return logging.getLogger(name)
