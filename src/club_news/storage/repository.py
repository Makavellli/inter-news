"""Small repositories over runtime run tables used by later phases."""

from __future__ import annotations

from typing import Any

from sqlalchemy.orm import Session

from club_news.storage.models import (
    ErrorCategory,
    JobRun,
    JobStatus,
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
