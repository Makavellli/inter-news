"""Application pipeline boundary."""

from club_news.pipeline.clusterer import cluster_stories, update_story_lifecycle
from club_news.pipeline.collector import CollectSummary, SourceCollectOutcome, collect_club
from club_news.pipeline.deduper import dedupe_club
from club_news.pipeline.normalizer import normalize_club
from club_news.pipeline.provenance import analyze_provenance

__all__ = [
    "CollectSummary",
    "SourceCollectOutcome",
    "analyze_provenance",
    "cluster_stories",
    "collect_club",
    "dedupe_club",
    "normalize_club",
    "update_story_lifecycle",
]
