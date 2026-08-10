"""Text normalization and content hashing."""

from __future__ import annotations

import hashlib
import re
import unicodedata

_WHITESPACE_RE = re.compile(r"[ \t\u00a0]+")
_MULTILINE_RE = re.compile(r"\n{3,}")


def normalize_text(value: str | None, *, normalize_unicode: bool = True) -> str:
    """Normalize title/body text for stable hashing and comparison."""
    if not value:
        return ""
    text = value.replace("\r\n", "\n").replace("\r", "\n")
    if normalize_unicode:
        text = unicodedata.normalize("NFC", text)
    text = _WHITESPACE_RE.sub(" ", text)
    text = "\n".join(line.strip() for line in text.split("\n"))
    text = _MULTILINE_RE.sub("\n\n", text)
    return text.strip()


def content_hash(normalized: str) -> str:
    """Stable SHA-256 of normalized text used for exact duplicate detection."""
    return hashlib.sha256(normalized.encode("utf-8", errors="replace")).hexdigest()
