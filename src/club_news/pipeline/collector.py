# 中文业务说明: 单俱乐部采集编排, 单信源失败不影响其他源。

"""Club collection orchestration with per-source failure isolation."""

from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass
from datetime import datetime

from sqlalchemy.orm import Session, sessionmaker

from club_news.config.models import ConfigBundle
from club_news.sources.base import SourceError
from club_news.sources.http import HttpClient
from club_news.sources.registry import SourceRegistry
from club_news.storage.models import ErrorCategory, JobStatus, SourceStatus, StageStatus
from club_news.storage.repository import (
    JobRunRepository,
    NewsItemRepository,
    RetrievedArtifactRepository,
    SourceRunRepository,
    StageRunRepository,
)


def config_hash(bundle: ConfigBundle) -> str:
    payload = json.dumps(bundle.model_dump(mode="json"), sort_keys=True, ensure_ascii=False)
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()


@dataclass(frozen=True)
class SourceCollectOutcome:
    source_id: str
    ok: bool
    item_count: int
    inserted: int
    error_category: ErrorCategory | None
    error_message: str | None


@dataclass(frozen=True)
class CollectSummary:
    club_id: str
    job_run_id: str
    status: JobStatus
    total_items: int
    sources: list[SourceCollectOutcome]


async def collect_club(
    *,
    bundle: ConfigBundle,
    club_id: str,
    since: datetime,
    session_factory: sessionmaker[Session],
    registry: SourceRegistry,
    http: HttpClient,
) -> CollectSummary:
    """Run one collect job for a club; a source failure never kills the job."""
    with session_factory() as session:
        jobs = JobRunRepository(session)
        job = jobs.create(
            club_id=club_id,
            config_version=str(bundle.schema_version),
            config_hash=config_hash(bundle),
            trigger="cli",
        )
        jobs.start(job)

        stages = StageRunRepository(session)
        stage = stages.create(job_run_id=job.id, stage="collect", ordering=1)
        stages.start(stage)

        enabled_sources = [
            source for source in bundle.sources if source.enabled and source.club_id == club_id
        ]
        outcomes: list[SourceCollectOutcome] = []
        total_items = 0

        for source in enabled_sources:
            source_runs = SourceRunRepository(session)
            source_run = source_runs.create(
                job_run_id=job.id,
                source_id=source.id,
                club_id=club_id,
            )
            source_runs.start(source_run)
            try:
                adapter = registry.resolve(source)
                result = await adapter.collect(source, since, http)
                inserted = NewsItemRepository(session).upsert(result.items)
                for artifact in result.artifacts:
                    RetrievedArtifactRepository(session).create(
                        source_id=source.id, artifact=artifact
                    )
                source_runs.finish(
                    source_run,
                    status=SourceStatus.SUCCESS,
                    fetched_count=len(result.items),
                )
                total_items += len(result.items)
                outcomes.append(
                    SourceCollectOutcome(
                        source_id=source.id,
                        ok=True,
                        item_count=len(result.items),
                        inserted=inserted,
                        error_category=None,
                        error_message=None,
                    )
                )
            except SourceError as exc:
                category = ErrorCategory.NETWORK if exc.kind == "network" else ErrorCategory.PARSE
                source_runs.finish(
                    source_run,
                    status=SourceStatus.FAILED,
                    error_category=category,
                    error_message=str(exc),
                )
                outcomes.append(
                    SourceCollectOutcome(
                        source_id=source.id,
                        ok=False,
                        item_count=0,
                        inserted=0,
                        error_category=category,
                        error_message=str(exc),
                    )
                )
            except Exception as exc:
                source_runs.finish(
                    source_run,
                    status=SourceStatus.FAILED,
                    error_category=ErrorCategory.INTERNAL,
                    error_message=str(exc),
                )
                outcomes.append(
                    SourceCollectOutcome(
                        source_id=source.id,
                        ok=False,
                        item_count=0,
                        inserted=0,
                        error_category=ErrorCategory.INTERNAL,
                        error_message=str(exc),
                    )
                )

        failed = [outcome for outcome in outcomes if not outcome.ok]
        job_error: str | None
        if not outcomes:
            job_status = JobStatus.FAILED
            job_error = "no enabled sources for club"
            stage_status = StageStatus.FAILED
        elif len(failed) == len(outcomes):
            job_status = JobStatus.FAILED
            job_error = _join_errors(failed)
            stage_status = StageStatus.FAILED
        elif failed:
            job_status = JobStatus.PARTIAL_SUCCESS
            job_error = _join_errors(failed)
            stage_status = StageStatus.SUCCESS
        else:
            job_status = JobStatus.SUCCESS
            job_error = None
            stage_status = StageStatus.SUCCESS

        stages.finish(
            stage,
            status=stage_status,
            stats={"sources": len(outcomes), "failed": len(failed), "items": total_items},
        )
        jobs.finish(
            job,
            status=job_status,
            error_category=ErrorCategory.NETWORK if failed else None,
            error_message=job_error,
        )
        job_run_id = job.id
        session.commit()

        return CollectSummary(
            club_id=club_id,
            job_run_id=job_run_id,
            status=job_status,
            total_items=total_items,
            sources=outcomes,
        )


def _join_errors(outcomes: list[SourceCollectOutcome]) -> str | None:
    messages = [f"{o.source_id}: {o.error_message}" for o in outcomes if o.error_message]
    return "; ".join(messages) if messages else None
