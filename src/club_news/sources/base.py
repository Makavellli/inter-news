# 中文业务说明: 信源适配器统一契约。

"""Source adapter contracts shared by all collectors."""

from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from datetime import datetime
from typing import Literal

from club_news.config.models import SourceConfig
from club_news.domain.news import NewsItem
from club_news.sources.http import HttpClient

SourceErrorKind = Literal["network", "parse", "config"]


class SourceError(Exception):
    """Adapter-level failure with a coarse category for run records."""

    def __init__(self, message: str, *, kind: SourceErrorKind = "parse") -> None:
        super().__init__(message)
        self.kind = kind


@dataclass(frozen=True)
class RetrievedArtifact:
    """Auditable evidence about one HTTP response (no full body stored)."""

    url: str
    status_code: int
    content_type: str | None
    headers: dict[str, str]
    body_hash: str
    body_preview: str
    body_size: int
    fetched_at: datetime


@dataclass
class CollectionResult:
    items: list[NewsItem] = field(default_factory=list)
    artifacts: list[RetrievedArtifact] = field(default_factory=list)


class SourceAdapter(ABC):
    """Turn one external protocol into normalized NewsItems."""

    source_type: str

    @abstractmethod
    def supports(self, source: SourceConfig) -> bool:
        """Return True when this adapter can collect ``source``."""

    @abstractmethod
    async def collect(
        self,
        source: SourceConfig,
        since: datetime,
        http: HttpClient,
    ) -> CollectionResult:
        """Collect items published at or after ``since`` (best effort)."""
