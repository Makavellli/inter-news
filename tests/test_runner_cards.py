"""Runner orchestration, locks and cards tests."""

from __future__ import annotations

import json
from datetime import UTC, datetime, timedelta
from pathlib import Path

from sqlalchemy import func, select
from sqlalchemy.orm import Session, sessionmaker

from club_news.config.loader import load_config
from club_news.config.models import ConfigBundle, SourceConfig
from club_news.domain.news import NewsItem
from club_news.jobs.locker import acquire_lock, heartbeat_lock, release_lock
from club_news.jobs.runner import STAGES, run_pipeline
from club_news.sources.base import CollectionResult, RetrievedArtifact, SourceAdapter
from club_news.sources.http import HttpClient, body_hash, utcnow
from club_news.sources.registry import SourceRegistry
from club_news.storage.db import create_engine, create_session_factory
from club_news.storage.migrations import upgrade_to_head
from club_news.storage.models import JobLockRecord, JobRun, JobStatus

NOW = datetime.now(UTC)
REPORT_DATE = "2026-08-10"


class FakeAdapter(SourceAdapter):
    source_type = "fake"

    def __init__(self, source_id: str) -> None:
        self._source_id = source_id

    def supports(self, source: SourceConfig) -> bool:
        return source.id == self._source_id

    async def collect(
        self, source: SourceConfig, since: datetime, http: HttpClient
    ) -> CollectionResult:
        item = NewsItem(
            club_id="inter",
            source_id=source.id,
            source_name=source.name,
            source_type=source.type,
            title=f"Story from {self._source_id}",
            url=f"https://example.com/{self._source_id}",
            canonical_url=f"https://example.com/{self._source_id}",
            external_id=f"{self._source_id}-1",
            content="Official: Inter completed the signing for Player A.",
            published_at=NOW,
            collected_at=NOW,
        )
        artifact = RetrievedArtifact(
            url=item.url,
            status_code=200,
            content_type="text/html",
            headers={},
            body_hash=body_hash("body"),
            body_preview="body",
            body_size=4,
            fetched_at=utcnow(),
        )
        return CollectionResult(items=[item], artifacts=[artifact])


def _prepare(
    tmp_config_dir: Path,
    tmp_db_url: str,
) -> tuple[ConfigBundle, sessionmaker[Session], SourceRegistry]:
    upgrade_to_head(tmp_db_url)
    bundle = load_config(tmp_config_dir)
    session_factory = create_session_factory(create_engine(tmp_db_url))
    registry = SourceRegistry(
        [
            FakeAdapter("inter_official_news"),
            FakeAdapter("fcinternews"),
        ]
    )
    return bundle, session_factory, registry


def test_run_pipeline_end_to_end(tmp_config_dir: Path, tmp_db_url: str, tmp_path: Path) -> None:
    bundle, session_factory, registry = _prepare(tmp_config_dir, tmp_db_url)

    result = run_pipeline(
        bundle=bundle,
        club_id="inter",
        since=NOW - timedelta(hours=12),
        report_date=REPORT_DATE,
        session_factory=session_factory,
        outputs_root=tmp_path / "outputs",
        registry=registry,
        http=HttpClient(max_retries=0),
    )

    assert result.status == JobStatus.SUCCESS
    assert [outcome.name for outcome in result.stages] == STAGES
    assert all(outcome.ok for outcome in result.stages)
    assert result.execution_report.is_file()

    payload = json.loads(result.execution_report.read_text(encoding="utf-8"))
    assert payload["status"] == "success"

    cards_dir = tmp_path / "outputs" / REPORT_DATE / "inter" / "cards"
    card_files = list(cards_dir.glob("*.html"))
    assert card_files, "expected at least one headline card"

    with session_factory() as session:
        assert session.scalar(select(func.count()).select_from(JobLockRecord)) == 0

    with session_factory() as session:
        job = session.get(JobRun, result.job_run_id)
        assert job is not None
        assert job.status == JobStatus.SUCCESS.value


def test_resume_from_cards(tmp_config_dir: Path, tmp_db_url: str, tmp_path: Path) -> None:
    bundle, session_factory, registry = _prepare(tmp_config_dir, tmp_db_url)
    run_pipeline(
        bundle=bundle,
        club_id="inter",
        since=NOW - timedelta(hours=12),
        report_date=REPORT_DATE,
        session_factory=session_factory,
        outputs_root=tmp_path / "outputs",
        registry=registry,
        http=HttpClient(max_retries=0),
    )

    resumed = run_pipeline(
        bundle=bundle,
        club_id="inter",
        since=NOW - timedelta(hours=12),
        report_date=REPORT_DATE,
        session_factory=session_factory,
        outputs_root=tmp_path / "outputs",
        resume_from="cards",
        registry=registry,
        http=HttpClient(max_retries=0),
    )

    assert resumed.status == JobStatus.SUCCESS
    assert [outcome.name for outcome in resumed.stages] == ["cards", "wechat"]


def test_lock_acquire_release_and_expiry(tmp_config_dir: Path, tmp_db_url: str) -> None:
    upgrade_to_head(tmp_db_url)
    session_factory = create_session_factory(create_engine(tmp_db_url))

    with session_factory() as session:
        assert acquire_lock(session, lock_key="k", run_id="r1") is True
        assert acquire_lock(session, lock_key="k", run_id="r2") is False
        assert heartbeat_lock(session, lock_key="k") is True
        assert release_lock(session, lock_key="k") is True
        assert release_lock(session, lock_key="k") is False
        session.commit()

    with session_factory() as session:
        assert acquire_lock(session, lock_key="k", run_id="r3") is True
        lock = session.scalar(select(JobLockRecord))
        assert lock is not None
        lock.expires_at = utcnow() - timedelta(seconds=1)
        session.flush()
        assert acquire_lock(session, lock_key="k", run_id="r4") is True
        session.commit()
