"""Application pipeline boundary."""

from club_news.pipeline.collector import CollectSummary, SourceCollectOutcome, collect_club

__all__ = ["CollectSummary", "SourceCollectOutcome", "collect_club"]
