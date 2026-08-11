"""Application pipeline boundary."""

from club_news.ai.factory import build_polish_provider
from club_news.ai.polish import CodexPolishProvider, MockPolishProvider, PolishProvider
from club_news.pipeline.clusterer import cluster_stories, update_story_lifecycle
from club_news.pipeline.collector import CollectSummary, SourceCollectOutcome, collect_club
from club_news.pipeline.compose import compose_edition, render_edition_artifact
from club_news.pipeline.deduper import dedupe_club
from club_news.pipeline.editor import edit_stories
from club_news.pipeline.evaluate import (
    EvaluationInputs,
    compute_metrics,
    latest_evaluation,
    save_evaluation,
)
from club_news.pipeline.facts import build_facts
from club_news.pipeline.normalizer import normalize_club
from club_news.pipeline.provenance import analyze_provenance
from club_news.pipeline.report import build_daily_report
from club_news.pipeline.scorer import score_stories
from club_news.pipeline.stage_artifact import add_artifact_input, record_artifact

__all__ = [
    "CodexPolishProvider",
    "CollectSummary",
    "EvaluationInputs",
    "MockPolishProvider",
    "PolishProvider",
    "SourceCollectOutcome",
    "add_artifact_input",
    "analyze_provenance",
    "build_daily_report",
    "build_facts",
    "build_polish_provider",
    "cluster_stories",
    "collect_club",
    "compose_edition",
    "compute_metrics",
    "dedupe_club",
    "edit_stories",
    "latest_evaluation",
    "normalize_club",
    "record_artifact",
    "render_edition_artifact",
    "save_evaluation",
    "score_stories",
    "update_story_lifecycle",
]
