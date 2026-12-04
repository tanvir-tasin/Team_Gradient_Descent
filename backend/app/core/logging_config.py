"""Structured JSON logging to stdout, shared by both services."""

import logging
import sys
from typing import TextIO

import structlog


def configure_logging(service: str, level: str = "INFO", stream: TextIO = sys.stdout) -> None:
    logging.basicConfig(format="%(message)s", stream=stream, level=level.upper(), force=True)
    # Uvicorn's access log is replaced by our own request log line.
    logging.getLogger("uvicorn.access").disabled = True
    structlog.configure(
        processors=[
            structlog.contextvars.merge_contextvars,
            structlog.processors.add_log_level,
            structlog.processors.TimeStamper(fmt="iso", utc=True, key="ts"),
            structlog.processors.StackInfoRenderer(),
            structlog.processors.format_exc_info,
            structlog.processors.JSONRenderer(),
        ],
        wrapper_class=structlog.make_filtering_bound_logger(logging.getLevelName(level.upper())),
        logger_factory=structlog.PrintLoggerFactory(file=stream),
        cache_logger_on_first_use=True,
    )
    structlog.contextvars.clear_contextvars()
    structlog.contextvars.bind_contextvars(service=service)


def get_logger(component: str) -> structlog.stdlib.BoundLogger:
    # Lazy proxy: no logger is built until first use, so configuration always applies.
    return structlog.get_logger(component=component)
