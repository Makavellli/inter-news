"""Application pipeline boundary."""

from club_news.ai.factory import build_polish_provider
from club_news.ai.polish import CodexPolishProvider, MockPolishProvider, PolishProvider
from club_news.pipeline.classify import classify_stories
from club_news.pipeline.clusterer import cluster_stories, update_story_lifecycle
from club_news.pipeline.collector import CollectSummary, SourceCollectOutcome, collect_club
from club_news.pipeline.compose import compose_edition, render_edition_artifact
from club_news.pipeline.context import apply_context_override, build_editorial_contexts
from club_news.pipeline.deduper import dedupe_club
from club_news.pipeline.discovery import (
    add_candidate,
    approve_candidate,
    list_candidates,
    scan_source_candidates,
)
from club_news.pipeline.editor import edit_stories
from club_news.pipeline.evaluate import (
    EvaluationInputs,
    compute_metrics,
    latest_evaluation,
    save_evaluation,
)
from club_news.pipeline.experiment import (
    build_comparison_report,
    decide_experiment,
    list_experiments,
    run_experiment,
    write_comparison_report,
)
from club_news.pipeline.facts import build_facts
from club_news.pipeline.health import latest_health, snapshot_source_health
from club_news.pipeline.match import (
    add_appearance,
    add_callup,
    add_lineup_rows,
    add_squad_membership,
    fixture_context_signals,
    upsert_fixture,
)
from club_news.pipeline.normalizer import normalize_club
from club_news.pipeline.provenance import analyze_provenance
from club_news.pipeline.rank import rank_stories
from club_news.pipeline.reliability import compute_reliability_snapshots, latest_reliability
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
    "add_appearance",
    "add_artifact_input",
    "add_callup",
    "add_candidate",
    "add_lineup_rows",
    "add_review_action",
    "add_squad_membership",
    "analyze_provenance",
    "apply_context_override",
    "approve_candidate",
    "build_comparison_report",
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
    "compute_reliability_snapshots",
    "decide_experiment",
    "dedupe_club",
    "edit_stories",
    "extract_transfer_claims",
    "fixture_context_signals",
    "latest_evaluation",
    "latest_health",
    "latest_reliability",
    "list_candidates",
    "list_cases",
    "list_experiments",
    "list_review_actions",
    "normalize_club",
    "rank_stories",
    "record_artifact",
    "record_outcome",
    "render_edition_artifact",
    "run_experiment",
    "save_evaluation",
    "scan_source_candidates",
    "score_stories",
    "snapshot_source_health",
    "update_story_lifecycle",
    "upsert_fixture",
    "write_comparison_report",
]
