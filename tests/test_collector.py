"""Collector orchestration, failure isolation and persistence tests."""

from __future__ import annotations

import asyncio
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.orm import Session, sessionmaker

from club_news.config.loader import load_config
from club_news.config.models import SourceConfig
from club_news.domain.news import NewsItem
from club_news.pipeline.collector import collect_club
from club_news.sources.base import CollectionResult, RetrievedArtifact, SourceAdapter, SourceError
from club_news.sources.http import HttpClient, body_hash, utcnow
from club_news.sources.registry import SourceRegistry
from club_news.storage.db import create_engine, create_session_factory
from club_news.storage.migrations import upgrade_to_head
from club_news.storage.models import ErrorCategory, JobRun, JobStatus, NewsItemRecord


class FakeAdapter(SourceAdapter):
    source_type = "fake"

    def __init__(self, *, source_id: str, fail: bool = False) -> None:
        self._source_id = source_id
        self._fail = fail

    def supports(self, source: SourceConfig) -> bool:
        return source.id == self._source_id

    async def collect(
        self,
        source: SourceConfig,
        since: datetime,
        http: HttpClient,
    ) -> CollectionResult:
        if self._fail:
            raise SourceError("simulated failure", kind="parse")
        item = NewsItem(
            club_id=source.club_id,
            source_id=source.id,
            source_name=source.name,
            source_type=source.type,
            title="Fake story",
            url="https://example.com/story",
            canonical_url="https://example.com/story",
            external_id="fake-1",
            published_at=utcnow(),
            collected_at=utcnow(),
        )
        artifact = RetrievedArtifact(
            url="https://example.com/story",
            status_code=200,
            content_type="text/html",
            headers={},
            body_hash=body_hash("body"),
            body_preview="body",
            body_size=4,
            fetched_at=utcnow(),
        )
        return CollectionResult(items=[item], artifacts=[artifact])


def _run(coro: Any) -> Any:
    return asyncio.run(coro)


def _session_factory(tmp_db_url: str) -> sessionmaker[Session]:
    upgrade_to_head(tmp_db_url)
    return create_session_factory(create_engine(tmp_db_url))


def test_collector_partial_success_and_persists(tmp_config_dir: Path, tmp_db_url: str) -> None:
    bundle = load_config(tmp_config_dir)
    registry = SourceRegistry(
        [
            FakeAdapter(source_id="inter_official_news"),
            FakeAdapter(source_id="fcinternews", fail=True),
        ]
    )
    since = datetime.now(UTC) - timedelta(hours=30)

    summary = _run(
        collect_club(
            bundle=bundle,
            club_id="inter",
            since=since,
            session_factory=_session_factory(tmp_db_url),
            registry=registry,
            http=HttpClient(max_retries=0),
        )
    )

    assert summary.status == JobStatus.PARTIAL_SUCCESS
    ok = next(o for o in summary.sources if o.source_id == "inter_official_news")
    assert ok.ok is True
    assert ok.item_count == 1
    assert ok.inserted == 1
    bad = next(o for o in summary.sources if o.source_id == "fcinternews")
    assert bad.ok is False
    assert bad.error_category == ErrorCategory.PARSE

    session_factory = create_session_factory(create_engine(tmp_db_url))
    with session_factory() as session:
        count = session.scalar(select(func.count()).select_from(NewsItemRecord))
        assert count == 1
        job = session.get(JobRun, summary.job_run_id)
        assert job is not None
        assert job.status == JobStatus.PARTIAL_SUCCESS.value


def test_collector_all_sources_fail(tmp_config_dir: Path, tmp_db_url: str) -> None:
    bundle = load_config(tmp_config_dir)
    registry = SourceRegistry(
        [
            FakeAdapter(source_id="inter_official_news", fail=True),
            FakeAdapter(source_id="fcinternews", fail=True),
        ]
    )
    since = datetime.now(UTC) - timedelta(hours=30)

    summary = _run(
        collect_club(
            bundle=bundle,
            club_id="inter",
            since=since,
            session_factory=_session_factory(tmp_db_url),
            registry=registry,
            http=HttpClient(max_retries=0),
        )
    )

    assert summary.status == JobStatus.FAILED
    assert all(not outcome.ok for outcome in summary.sources)


def test_collector_deduplicates_external_id(tmp_config_dir: Path, tmp_db_url: str) -> None:
    bundle = load_config(tmp_config_dir)
    registry = SourceRegistry(
        [
            FakeAdapter(source_id="inter_official_news"),
            FakeAdapter(source_id="fcinternews"),
        ]
    )
    since = datetime.now(UTC) - timedelta(hours=30)

    first = _run(
        collect_club(
            bundle=bundle,
            club_id="inter",
            since=since,
            session_factory=_session_factory(tmp_db_url),
            registry=registry,
            http=HttpClient(max_retries=0),
        )
    )
    second = _run(
        collect_club(
            bundle=bundle,
            club_id="inter",
            since=since,
            session_factory=_session_factory(tmp_db_url),
            registry=registry,
            http=HttpClient(max_retries=0),
        )
    )

    assert first.sources[0].inserted == 1
    assert first.sources[1].inserted == 1
    assert all(outcome.inserted == 0 for outcome in second.sources)
    session_factory = create_session_factory(create_engine(tmp_db_url))
    with session_factory() as session:
        count = session.scalar(select(func.count()).select_from(NewsItemRecord))
        assert count == 2
