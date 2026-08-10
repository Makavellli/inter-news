# 中文业务说明: 仓储层, 负责幂等写入与查询。

"""Small repositories over runtime run tables used by later phases."""

from __future__ import annotations

import hashlib
from collections.abc import Sequence
from typing import Any, cast

from sqlalchemy.dialects.sqlite import insert as sqlite_insert
from sqlalchemy.engine import CursorResult
from sqlalchemy.orm import Session

from club_news.domain.news import NewsItem
from club_news.sources.base import RetrievedArtifact
from club_news.storage.models import (
    ErrorCategory,
    JobRun,
    JobStatus,
    NewsItemRecord,
    RetrievedArtifactRecord,
    SourceRun,
    SourceStatus,
    StageRun,
    StageStatus,
    utcnow,
)


class JobRunRepository:
    def __init__(self, session: Session) -> None:
        self._session = session

    def create(
        self,
        *,
        club_id: str,
        config_version: str,
        config_hash: str,
        trigger: str = "manual",
        data: dict[str, Any] | None = None,
    ) -> JobRun:
        run = JobRun(
            club_id=club_id,
            config_version=config_version,
            config_hash=config_hash,
            trigger=trigger,
            data=data or {},
        )
        self._session.add(run)
        self._session.flush()
        return run

    def start(self, run: JobRun) -> JobRun:
        run.status = JobStatus.RUNNING.value
        run.started_at = utcnow()
        run.heartbeat_at = utcnow()
        self._session.flush()
        return run

    def touch_heartbeat(self, run: JobRun) -> JobRun:
        run.heartbeat_at = utcnow()
        self._session.flush()
        return run

    def finish(
        self,
        run: JobRun,
        *,
        status: JobStatus,
        error_category: ErrorCategory | None = None,
        error_message: str | None = None,
    ) -> JobRun:
        run.status = status.value
        run.finished_at = utcnow()
        run.error_category = error_category.value if error_category else None
        run.error_message = error_message
        self._session.flush()
        return run


class StageRunRepository:
    def __init__(self, session: Session) -> None:
        self._session = session

    def create(self, *, job_run_id: str, stage: str, ordering: int = 0) -> StageRun:
        run = StageRun(job_run_id=job_run_id, stage=stage, ordering=ordering)
        self._session.add(run)
        self._session.flush()
        return run

    def start(self, run: StageRun) -> StageRun:
        run.status = StageStatus.RUNNING.value
        run.started_at = utcnow()
        self._session.flush()
        return run

    def finish(
        self,
        run: StageRun,
        *,
        status: StageStatus,
        error_category: ErrorCategory | None = None,
        error_message: str | None = None,
        stats: dict[str, Any] | None = None,
    ) -> StageRun:
        run.status = status.value
        run.finished_at = utcnow()
        run.error_category = error_category.value if error_category else None
        run.error_message = error_message
        if stats is not None:
            run.stats = stats
        self._session.flush()
        return run


class SourceRunRepository:
    def __init__(self, session: Session) -> None:
        self._session = session

    def create(
        self,
        *,
        job_run_id: str,
        source_id: str,
        club_id: str,
        attempt: int = 1,
    ) -> SourceRun:
        run = SourceRun(
            job_run_id=job_run_id,
            source_id=source_id,
            club_id=club_id,
            attempt=attempt,
        )
        self._session.add(run)
        self._session.flush()
        return run

    def start(self, run: SourceRun) -> SourceRun:
        run.status = SourceStatus.RUNNING.value
        run.started_at = utcnow()
        self._session.flush()
        return run

    def finish(
        self,
        run: SourceRun,
        *,
        status: SourceStatus,
        fetched_count: int | None = None,
        http_status: int | None = None,
        error_category: ErrorCategory | None = None,
        error_message: str | None = None,
        stats: dict[str, Any] | None = None,
    ) -> SourceRun:
        run.status = status.value
        run.finished_at = utcnow()
        if fetched_count is not None:
            run.fetched_count = fetched_count
        if http_status is not None:
            run.http_status = http_status
        run.error_category = error_category.value if error_category else None
        run.error_message = error_message
        if stats is not None:
            run.stats = stats
        self._session.flush()
        return run


class NewsItemRepository:
    """Upsert normalized articles keyed by (source_id, external_id)."""

    def __init__(self, session: Session) -> None:
        self._session = session

    def upsert(self, items: Sequence[NewsItem]) -> int:
        records: list[dict[str, Any]] = []
        for item in items:
            external_id = item.external_id or (
                f"url:{hashlib.sha256(item.canonical_url.encode()).hexdigest()}"
            )
            records.append(
                {
                    "club_id": item.club_id,
                    "source_id": item.source_id,
                    "source_type": item.source_type,
                    "external_id": external_id,
                    "title": item.title,
                    "url": item.url,
                    "canonical_url": item.canonical_url,
                    "published_at": item.published_at,
                    "published_raw": item.published_raw,
                    "collected_at": item.collected_at,
                    "author": item.author,
                    "language": item.language,
                    "summary": item.summary,
                    "content": item.content,
                    "image_url": item.image_url,
                    "category": item.category,
                    "data": item.data,
                }
            )
        if not records:
            return 0
        statement = sqlite_insert(NewsItemRecord).values(records)
        statement = statement.on_conflict_do_nothing(index_elements=["source_id", "external_id"])
        result = cast(CursorResult[Any], self._session.execute(statement))
        self._session.flush()
        return max(result.rowcount or 0, 0)


class RetrievedArtifactRepository:
    def __init__(self, session: Session) -> None:
        self._session = session

    def create(self, *, source_id: str, artifact: RetrievedArtifact) -> RetrievedArtifactRecord:
        record = RetrievedArtifactRecord(
            source_id=source_id,
            url=artifact.url,
            status_code=artifact.status_code,
            content_type=artifact.content_type,
            headers=artifact.headers,
            body_hash=artifact.body_hash,
            body_preview=artifact.body_preview,
            body_size=artifact.body_size,
            fetched_at=artifact.fetched_at,
        )
        self._session.add(record)
        self._session.flush()
        return record
