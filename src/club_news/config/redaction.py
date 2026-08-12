"""Recursive redaction for secrets in config dumps and structured logs."""

from __future__ import annotations

import re
from typing import Any

import yaml

_SECRET_KEY_PATTERN = re.compile(
    r"(^|[_-])(secret|password|api[_-]?key|private[_-]?key|credential|"
    r"access[_-]?token|refresh[_-]?token|token)($|[_-])",
    re.IGNORECASE,
)

REDACTED = "***"


def is_secret_key(key: str) -> bool:
    """Return True when a key name looks like a secret field."""
    return bool(_SECRET_KEY_PATTERN.search(key))


def redact(value: Any, key: str = "") -> Any:
    """Recursively replace secret values while preserving structure."""
    if is_secret_key(key):
        return REDACTED
    if isinstance(value, dict):
        return {str(k): redact(v, str(k)) for k, v in value.items()}
    if isinstance(value, list):
        return [redact(v, key) for v in value]
    return value


def redact_yaml(value: Any) -> str:
    """Serialize ``value`` to YAML with secret values redacted."""
    return yaml.safe_dump(redact(value), allow_unicode=True, sort_keys=False)
