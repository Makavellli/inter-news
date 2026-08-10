"""Application pipeline boundary."""

from club_news.pipeline.collector import CollectSummary, SourceCollectOutcome, collect_club
from club_news.pipeline.deduper import dedupe_club
from club_news.pipeline.normalizer import normalize_club

__all__ = [
    "CollectSummary",
    "SourceCollectOutcome",
    "collect_club",
    "dedupe_club",
    "normalize_club",
]
