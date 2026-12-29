"""Structured logging configuration with secret redaction."""

from __future__ import annotations

import logging
import sys
from typing import Any

import structlog


_SENSITIVE_KEYS = {
    "api_key",
    "gemini_api_key",
    "openai_api_key",
    "anthropic_api_key",
    "authorization",
    "x-api-key",
    "x-goog-api-key",
    "token",
    "secret",
}


def _redact_secrets(_: Any, __: str, event_dict: dict[str, Any]) -> dict[str, Any]:
    for key in list(event_dict.keys()):
        if any(s in key.lower() for s in _SENSITIVE_KEYS):
            event_dict[key] = "[REDACTED]"
    return event_dict


def configure_logging(level: str = "INFO") -> None:
    log_level = getattr(logging, level.upper(), logging.INFO)
    logging.basicConfig(
        format="%(message)s",
        stream=sys.stdout,
        level=log_level,
    )
    structlog.configure(
        processors=[
            structlog.contextvars.merge_contextvars,
            structlog.processors.add_log_level,
            structlog.processors.TimeStamper(fmt="iso", utc=True),
            _redact_secrets,
            structlog.processors.JSONRenderer(),
        ],
        wrapper_class=structlog.make_filtering_bound_logger(log_level),
        cache_logger_on_first_use=True,
    )


def get_logger(name: str = "brm_workbench") -> structlog.stdlib.BoundLogger:
    return structlog.get_logger(name)
