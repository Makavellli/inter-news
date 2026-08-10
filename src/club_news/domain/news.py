"""Pure domain models for collected news items."""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Any

from pydantic import BaseModel, ConfigDict, Field


def utcnow() -> datetime:
    return datetime.now(UTC)


class NewsItem(BaseModel):
    """Normalized article produced by any source adapter."""

    model_config = ConfigDict(extra="forbid")

    club_id: str
    source_id: str
    source_name: str
    source_type: str
    title: str
    url: str
    canonical_url: str
    external_id: str | None = None
    published_at: datetime | None = None
    published_raw: str | None = None
    collected_at: datetime = Field(default_factory=utcnow)
    author: str | None = None
    language: str | None = None
    summary: str | None = None
    content: str | None = None
    image_url: str | None = None
    category: str | None = None
    data: dict[str, Any] = Field(default_factory=dict)
