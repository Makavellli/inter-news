"""Application pipeline boundary."""

from club_news.pipeline.clusterer import cluster_stories, update_story_lifecycle
from club_news.pipeline.collector import CollectSummary, SourceCollectOutcome, collect_club
from club_news.pipeline.deduper import dedupe_club
from club_news.pipeline.facts import build_facts
from club_news.pipeline.normalizer import normalize_club
from club_news.pipeline.provenance import analyze_provenance
from club_news.pipeline.report import build_daily_report
from club_news.pipeline.scorer import score_stories

__all__ = [
    "CollectSummary",
    "SourceCollectOutcome",
    "analyze_provenance",
    "build_daily_report",
    "build_facts",
    "cluster_stories",
    "collect_club",
    "dedupe_club",
    "normalize_club",
    "score_stories",
    "update_story_lifecycle",
]
