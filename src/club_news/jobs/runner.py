# 中文业务说明: 全流水线编排, 含锁/断点续跑/进度/执行报告。

"""End-to-end pipeline runner with lock, resume and execution report."""

from __future__ import annotations

import asyncio
import json
import os
import time
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path

from sqlalchemy import select
from sqlalchemy.orm import Session, sessionmaker

from club_news.ai.factory import build_polish_provider
from club_news.ai.polish import resolve_polish_system_prompt
from club_news.ai.providers import MockProvider
from club_news.config.models import ConfigBundle
from club_news.jobs.locker import acquire_lock, release_lock
from club_news.jobs.progress import ProgressTracker
from club_news.pipeline.classify import classify_stories
from club_news.pipeline.clusterer import cluster_stories, update_story_lifecycle
from club_news.pipeline.collector import config_hash
from club_news.pipeline.compose import compose_edition, render_edition_artifact
from club_news.pipeline.context import build_editorial_contexts
from club_news.pipeline.deduper import dedupe_club
from club_news.pipeline.editor import edit_stories
from club_news.pipeline.facts import build_facts
from club_news.pipeline.normalizer import normalize_club
from club_news.pipeline.provenance import analyze_provenance
from club_news.pipeline.rank import rank_stories
from club_news.pipeline.report import build_daily_report
from club_news.pipeline.scorer import score_stories
from club_news.render.cards import render_cards
from club_news.sources import SourceRegistry, build_default_registry
from club_news.sources.base import SourceError
from club_news.sources.http import HttpClient
from club_news.storage.models import (
    DailyReportRecord,
    EditionRunRecord,
    JobStatus,
    SourceStatus,
    StageStatus,
)
from club_news.storage.repository import (
    JobRunRepository,
    NewsItemRepository,
    RetrievedArtifactRepository,
    SourceRunRepository,
    StageRunRepository,
)
from club_news.wechat.publisher import push_edition_draft

STAGES = [
    "collect",
    "normalize",
    "dedupe",
    "provenance",
    "stories",
    "facts",
    "score",
    "classify",
    "context",
    "rank",
    "edit",
    "report",
    "cards",
    "wechat",
]


@dataclass(frozen=True)
class StageOutcome:
    name: str
    ok: bool
    seconds: float
    error: str | None


@dataclass(frozen=True)
class RunResult:
    job_run_id: str
    lock_key: str
    status: JobStatus
    stages: list[StageOutcome]
    execution_report: Path


def run_pipeline(
    *,
    bundle: ConfigBundle,
    club_id: str,
    since: datetime,
    report_date: str,
    session_factory: sessionmaker[Session],
    outputs_root: Path,
    resume_from: str | None = None,
    dry_run: bool = False,
    registry: SourceRegistry | None = None,
    http: HttpClient | None = None,
    config_dir: Path | None = None,
) -> RunResult:
    lock_key = f"run:{club_id}:{report_date}"
    registry = registry or build_default_registry()
    http = http or HttpClient()

    outcomes: list[StageOutcome] = []
    job_status = JobStatus.SUCCESS
    with session_factory() as session:
        jobs = JobRunRepository(session)
        run = jobs.create(
            club_id=club_id,
            config_version=str(bundle.schema_version),
            config_hash=config_hash(bundle),
            trigger="run",
        )
        if not acquire_lock(session, lock_key=lock_key, run_id=run.id):
            raise RuntimeError(f"lock busy: {lock_key}")
        jobs.start(run)
        tracker = ProgressTracker(
            outputs_root / report_date / club_id / "progress.json",
            run_id=run.id,
            club_id=club_id,
            report_date=report_date,
            stages=STAGES,
        )
        try:
            resume_index = STAGES.index(resume_from) if resume_from in STAGES else 0
            for index, stage in enumerate(STAGES):
                if index < resume_index:
                    continue
                tracker.begin_stage(stage, index)
                outcome = _run_stage(
                    session,
                    run_id=run.id,
                    stage=stage,
                    bundle=bundle,
                    club_id=club_id,
                    since=since,
                    report_date=report_date,
                    outputs_root=outputs_root,
                    registry=registry,
                    http=http,
                    tracker=tracker,
                    config_dir=config_dir,
                )
                outcomes.append(outcome)
                if not outcome.ok:
                    job_status = JobStatus.FAILED
                    break
            if dry_run:
                session.rollback()
            else:
                jobs.finish(run, status=job_status)
                session.commit()
        except Exception as exc:
            job_status = JobStatus.FAILED
            if not any(outcome.name == "error" for outcome in outcomes):
                outcomes.append(StageOutcome("error", False, 0.0, str(exc)))
            session.rollback()
        finally:
            release_lock(session, lock_key=lock_key)
            session.commit()

    execution_report = _write_execution_report(
        outputs_root,
        report_date,
        run_id=run.id,
        club_id=club_id,
        status=job_status,
        outcomes=outcomes,
    )
    return RunResult(
        job_run_id=run.id,
        lock_key=lock_key,
        status=job_status,
        stages=outcomes,
        execution_report=execution_report,
    )


def _run_stage(
    session: Session,
    *,
    run_id: str,
    stage: str,
    bundle: ConfigBundle,
    club_id: str,
    since: datetime,
    report_date: str,
    outputs_root: Path,
    registry: SourceRegistry,
    http: HttpClient,
    tracker: ProgressTracker,
    config_dir: Path | None,
) -> StageOutcome:
    stages = StageRunRepository(session)
    stage_run = stages.create(job_run_id=run_id, stage=stage, ordering=STAGES.index(stage))
    stages.start(stage_run)
    started = time.monotonic()
    try:
        _dispatch(
            session,
            run_id=run_id,
            stage=stage,
            bundle=bundle,
            club_id=club_id,
            since=since,
            report_date=report_date,
            outputs_root=outputs_root,
            registry=registry,
            tracker=tracker,
            http=http,
            config_dir=config_dir,
        )
    except Exception as exc:
        stages.finish(
            stage_run,
            status=StageStatus.FAILED,
            error_message=str(exc),
            stats={"seconds": round(time.monotonic() - started, 3)},
        )
        return StageOutcome(stage, False, time.monotonic() - started, str(exc))
    stages.finish(
        stage_run,
        status=StageStatus.SUCCESS,
        stats={"seconds": round(time.monotonic() - started, 3)},
    )
    return StageOutcome(stage, True, time.monotonic() - started, None)


def _dispatch(
    session: Session,
    *,
    run_id: str,
    stage: str,
    bundle: ConfigBundle,
    club_id: str,
    since: datetime,
    report_date: str,
    outputs_root: Path,
    registry: SourceRegistry,
    http: HttpClient,
    tracker: ProgressTracker,
    config_dir: Path | None,
) -> None:
    if stage == "collect":
        asyncio.run(
            _collect_inline(
                session,
                run_id=run_id,
                bundle=bundle,
                club_id=club_id,
                since=since,
                registry=registry,
                http=http,
                tracker=tracker,
            )
        )
    elif stage == "normalize":
        normalize_club(session, club_id=club_id, rules=bundle.normalization)
    elif stage == "dedupe":
        dedupe_club(session, club_id=club_id, rules_version=bundle.normalization.rules_version)
    elif stage == "provenance":
        analyze_provenance(session, club_id=club_id, reporters=bundle.reporters)
    elif stage == "stories":
        cluster_stories(session, club_id=club_id, rules=bundle.clustering)
        update_story_lifecycle(session, club_id=club_id, rules=bundle.clustering)
    elif stage == "facts":
        build_facts(session, club_id=club_id, provider=MockProvider())
    elif stage == "score":
        score_stories(
            session,
            club_id=club_id,
            rules=bundle.scoring,
            authority_source_ids={
                source.id for source in bundle.sources if "authority" in source.roles
            },
        )
    elif stage == "classify":
        classify_stories(
            session,
            club_id=club_id,
            rules=bundle.classification,
            authority_source_ids=_authority_sources(bundle),
        )
    elif stage == "context":
        build_editorial_contexts(
            session,
            club_id=club_id,
            business_date=report_date,
            rules=bundle.contexts,
            match_rules=bundle.match,
        )
    elif stage == "rank":
        rank_stories(
            session,
            club_id=club_id,
            business_date=report_date,
            ranking=bundle.ranking,
            editorial=bundle.editorial,
            authority_source_ids=_authority_sources(bundle),
        )
    elif stage == "edit":
        edit_stories(
            session,
            club_id=club_id,
            provider=build_polish_provider(
                bundle.ai,
                system_prompt=resolve_polish_system_prompt(bundle.prompts),
            ),
        )

    elif stage == "report":
        record, _paths = build_daily_report(
            session,
            club_id=club_id,
            report_date=report_date,
            outputs_root=outputs_root,
            since=since,
        )
        session.flush()
        _compose_default_edition(
            session,
            bundle=bundle,
            club_id=club_id,
            report_date=report_date,
            since=since,
            outputs_root=outputs_root,
        )
        render_cards(record.data, outputs_root / report_date / club_id / "cards")
    elif stage == "cards":
        existing = session.scalar(
            select(DailyReportRecord).where(
                DailyReportRecord.club_id == club_id,
                DailyReportRecord.report_date == report_date,
            )
        )
        if existing is not None:
            render_cards(existing.data, outputs_root / report_date / club_id / "cards")
    elif stage == "wechat":
        if not bundle.wechat.auto_push:
            return
        edition = session.scalar(
            select(EditionRunRecord)
            .where(
                EditionRunRecord.club_id == club_id,
                EditionRunRecord.business_date == report_date,
            )
            .order_by(EditionRunRecord.created_at.desc())
        )
        if edition is None:
            raise RuntimeError("未找到可推送的 Edition, 跳过公众号草稿推送")
        wechat_config_root = config_dir or Path(os.getenv("CLUB_NEWS_CONFIG_DIR", "config"))
        push_edition_draft(
            session,
            edition_id=edition.id,
            config=bundle.wechat,
            config_root=wechat_config_root,
            outputs_root=outputs_root,
        )


def _compose_default_edition(
    session: Session,
    *,
    bundle: ConfigBundle,
    club_id: str,
    report_date: str,
    since: datetime | None,
    outputs_root: Path,
) -> None:
    """run 的 report 阶段兼容产出默认 Edition, 供后续渠道(公众号)推送。"""
    edition = compose_edition(
        session,
        club_id=club_id,
        business_date=report_date,
        since=since,
        outputs_root=outputs_root,
        profile_id=bundle.editorial.default_profile,
        source_run_id=None,
        authority_source_ids=_authority_sources(bundle),
        editorial=bundle.editorial,
    )
    default_template = next(
        (
            profile.layout_template
            for profile in bundle.editorial.profiles
            if profile.id == bundle.editorial.default_profile
        ),
        "daily-clean",
    )
    render_edition_artifact(
        session,
        edition_id=edition.id,
        outputs_root=outputs_root,
        formats=("markdown", "html"),
        template_id=default_template,
        templates=bundle.editorial.templates,
    )
    session.flush()


def _authority_sources(bundle: ConfigBundle) -> set[str]:
    """从配置提取 authority 角色信源, 供分类/评分/排序判断官方来源。"""
    return {source.id for source in bundle.sources if "authority" in source.roles}


async def _collect_inline(
    session: Session,
    *,
    run_id: str,
    bundle: ConfigBundle,
    club_id: str,
    since: datetime,
    registry: SourceRegistry,
    http: HttpClient,
    tracker: ProgressTracker,
) -> None:
    sources = [source for source in bundle.sources if source.enabled and source.club_id == club_id]
    for source in sources:
        tracker.begin_source(source.id)
        source_runs = SourceRunRepository(session)
        source_run = source_runs.create(
            job_run_id=run_id,
            source_id=source.id,
            club_id=club_id,
        )
        source_runs.start(source_run)
        try:
            adapter = registry.resolve(source)
            result = await adapter.collect(source, since, http)
            NewsItemRepository(session).upsert(result.items)
            for artifact in result.artifacts:
                RetrievedArtifactRepository(session).create(source_id=source.id, artifact=artifact)
            source_runs.finish(
                source_run,
                status=SourceStatus.SUCCESS,
                fetched_count=len(result.items),
            )
            tracker.finish_source(source.id, ok=True, items=len(result.items))
        except SourceError as exc:
            source_runs.finish(
                source_run,
                status=SourceStatus.FAILED,
                error_message=str(exc),
            )
            tracker.finish_source(source.id, ok=False, error=str(exc))
        except Exception as exc:
            source_runs.finish(
                source_run,
                status=SourceStatus.FAILED,
                error_message=str(exc),
            )
            tracker.finish_source(source.id, ok=False, error=str(exc))


def _write_execution_report(
    outputs_root: Path,
    report_date: str,
    *,
    run_id: str,
    club_id: str,
    status: JobStatus,
    outcomes: list[StageOutcome],
) -> Path:
    out_dir = outputs_root / report_date / club_id
    out_dir.mkdir(parents=True, exist_ok=True)
    path = out_dir / "execution-report.json"
    payload = {
        "run_id": run_id,
        "club_id": club_id,
        "report_date": report_date,
        "status": status.value,
        "stages": [
            {
                "name": outcome.name,
                "ok": outcome.ok,
                "seconds": round(outcome.seconds, 3),
                "error": outcome.error,
            }
            for outcome in outcomes
        ],
    }
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return path
