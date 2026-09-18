"""Database migration, pragma and repository tests."""

from __future__ import annotations

from sqlalchemy import func, inspect, select

from club_news.storage.db import create_engine, create_session_factory
from club_news.storage.migrations import current_revision, upgrade_to_head
from club_news.storage.models import (
    ErrorCategory,
    JobRun,
    JobStatus,
    SourceRun,
    SourceStatus,
    StageRun,
    StageStatus,
)
from club_news.storage.repository import (
    JobRunRepository,
    SourceRunRepository,
    StageRunRepository,
)

EXPECTED_TABLES = {
    "job_runs",
    "stage_runs",
    "source_runs",
    "news_items",
    "retrieved_artifacts",
    "dedup_candidates",
    "provenance_edges",
    "stories",
    "story_members",
    "facts",
    "fact_evidence",
    "story_decisions",
    "daily_reports",
    "job_locks",
    "quality_evaluations",
    "stage_artifacts",
    "stage_artifact_inputs",
    "input_snapshots",
    "edition_runs",
    "edition_modules",
    "edition_items",
    "render_artifacts",
    "story_classifications",
    "editorial_contexts",
    "rank_decisions",
    "review_actions",
    "transfer_cases",
    "transfer_claims",
    "transfer_claim_evidence",
    "transfer_claim_outcomes",
    "transfer_probability_snapshots",
    "source_candidates",
    "source_candidate_evidence",
    "source_health_snapshots",
    "reliability_snapshots",
    "fixtures",
    "lineups",
    "player_appearances",
    "squad_memberships",
    "national_team_callups",
    "experiment_runs",
    "operation_requests",
    "operation_events",
    "audit_events",
    "publication_records",
    "alembic_version",
}


def test_upgrade_creates_runtime_tables(tmp_db_url: str) -> None:
    upgrade_to_head(tmp_db_url)

    engine = create_engine(tmp_db_url)
    inspector = inspect(engine)
    tables = set(inspector.get_table_names())

    assert tables >= EXPECTED_TABLES
    assert current_revision(tmp_db_url) == "0020"


def test_upgrade_is_idempotent(tmp_db_url: str) -> None:
    upgrade_to_head(tmp_db_url)
    upgrade_to_head(tmp_db_url)

    engine = create_engine(tmp_db_url)
    inspector = inspect(engine)
    assert set(inspector.get_table_names()) == EXPECTED_TABLES
    assert current_revision(tmp_db_url) == "0020"


def test_current_revision_is_none_before_upgrade(tmp_db_url: str) -> None:
    assert current_revision(tmp_db_url) is None


def test_sqlite_pragmas_are_applied(tmp_db_url: str) -> None:
    upgrade_to_head(tmp_db_url)
    engine = create_engine(tmp_db_url)

    with engine.connect() as connection:
        assert connection.exec_driver_sql("PRAGMA foreign_keys").scalar_one() == 1
        assert connection.exec_driver_sql("PRAGMA journal_mode").scalar_one() == "wal"
        assert connection.exec_driver_sql("PRAGMA busy_timeout").scalar_one() == 30000


def test_run_repositories_roundtrip(tmp_db_url: str) -> None:
    upgrade_to_head(tmp_db_url)
    engine = create_engine(tmp_db_url)
    session_factory = create_session_factory(engine)

    run_id: str
    with session_factory() as session:
        jobs = JobRunRepository(session)
        run = jobs.create(
            club_id="inter",
            config_version="1",
            config_hash="abc123",
            trigger="test",
            data={"note": "smoke"},
        )
        jobs.start(run)

        stages = StageRunRepository(session)
        stage = stages.create(job_run_id=run.id, stage="collect", ordering=1)
        stages.start(stage)
        stages.finish(stage, status=StageStatus.SUCCESS, stats={"items": 3})

        sources = SourceRunRepository(session)
        source = sources.create(job_run_id=run.id, source_id="fcinternews", club_id="inter")
        sources.start(source)
        sources.finish(
            source,
            status=SourceStatus.SUCCESS,
            fetched_count=12,
            http_status=200,
        )

        jobs.finish(run, status=JobStatus.SUCCESS)
        run_id = run.id
        session.commit()

    with session_factory() as session:
        persisted = session.get(JobRun, run_id)
        assert persisted is not None
        assert persisted.status == JobStatus.SUCCESS.value
        assert persisted.started_at is not None
        assert persisted.started_at.tzinfo is not None
        assert persisted.finished_at is not None
        assert persisted.error_category is None
        assert persisted.data == {"note": "smoke"}

        stage_count = session.scalar(
            select(func.count()).select_from(StageRun).where(StageRun.job_run_id == run_id)
        )
        source_count = session.scalar(
            select(func.count()).select_from(SourceRun).where(SourceRun.job_run_id == run_id)
        )
        assert stage_count == 1
        assert source_count == 1


def test_failed_job_records_error_category(tmp_db_url: str) -> None:
    upgrade_to_head(tmp_db_url)
    engine = create_engine(tmp_db_url)
    session_factory = create_session_factory(engine)

    with session_factory() as session:
        jobs = JobRunRepository(session)
        run = jobs.create(club_id="inter", config_version="1", config_hash="abc")
        jobs.start(run)
        jobs.finish(
            run,
            status=JobStatus.FAILED,
            error_category=ErrorCategory.NETWORK,
            error_message="timeout",
        )
        run_id = run.id
        session.commit()

    with session_factory() as session:
        persisted = session.get(JobRun, run_id)
        assert persisted is not None
        assert persisted.status == JobStatus.FAILED.value
        assert persisted.error_category == ErrorCategory.NETWORK.value
        assert persisted.error_message == "timeout"
