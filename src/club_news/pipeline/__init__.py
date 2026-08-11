"""Application pipeline boundary."""

from club_news.ai.factory import build_polish_provider
from club_news.ai.polish import CodexPolishProvider, MockPolishProvider, PolishProvider
from club_news.pipeline.classify import classify_stories
from club_news.pipeline.clusterer import cluster_stories, update_story_lifecycle
from club_news.pipeline.collector import CollectSummary, SourceCollectOutcome, collect_club
from club_news.pipeline.compose import compose_edition, render_edition_artifact
from club_news.pipeline.context import apply_context_override, build_editorial_contexts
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
from club_news.pipeline.rank import rank_stories
from club_news.pipeline.report import build_daily_report
from club_news.pipeline.review import add_review_action, list_review_actions
from club_news.pipeline.scorer import score_stories
from club_news.pipeline.stage_artifact import add_artifact_input, record_artifact
from club_news.pipeline.transfer import (
    compute_probability,
    extract_transfer_claims,
    list_cases,
    record_outcome,
)

__all__ = [
    "CodexPolishProvider",
    "CollectSummary",
    "EvaluationInputs",
    "MockPolishProvider",
    "PolishProvider",
    "SourceCollectOutcome",
    "add_artifact_input",
    "add_review_action",
    "analyze_provenance",
    "apply_context_override",
    "build_daily_report",
    "build_editorial_contexts",
    "build_facts",
    "build_polish_provider",
    "classify_stories",
    "cluster_stories",
    "collect_club",
    "compose_edition",
    "compute_metrics",
    "compute_probability",
    "dedupe_club",
    "edit_stories",
    "extract_transfer_claims",
    "latest_evaluation",
    "list_cases",
    "list_review_actions",
    "normalize_club",
    "rank_stories",
    "record_artifact",
    "record_outcome",
    "render_edition_artifact",
    "save_evaluation",
    "score_stories",
    "update_story_lifecycle",
]
