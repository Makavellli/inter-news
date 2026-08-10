"""External source adapter boundary."""

from club_news.sources.base import (
    CollectionResult,
    RetrievedArtifact,
    SourceAdapter,
    SourceError,
)
from club_news.sources.fcinternews import FCInterNewsSourceAdapter
from club_news.sources.http import HttpClient
from club_news.sources.inter_official import InterOfficialSourceAdapter
from club_news.sources.registry import SourceAdapterNotFound, SourceRegistry
from club_news.sources.rss import RSSSourceAdapter


def build_default_registry() -> SourceRegistry:
    return SourceRegistry(
        [
            InterOfficialSourceAdapter(),
            FCInterNewsSourceAdapter(),
            RSSSourceAdapter(),
        ]
    )


__all__ = [
    "CollectionResult",
    "FCInterNewsSourceAdapter",
    "HttpClient",
    "InterOfficialSourceAdapter",
    "RSSSourceAdapter",
    "RetrievedArtifact",
    "SourceAdapter",
    "SourceAdapterNotFound",
    "SourceError",
    "SourceRegistry",
    "build_default_registry",
]
