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
from typing import Any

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
from club_news.pipeline.coverage import prepare_snapshot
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
    InputSnapshotRecord,
    JobRun,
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
from club_news.wechat.client import WechatClient
from club_news.wechat.publisher import push_edition_draft
from club_news.wechat.review import DraftReviewBlocked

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
    # 阶段完成但结果降级(如部分信源采集失败): 流水线继续, Job 记 PARTIAL_SUCCESS。
    degraded: bool = False
    degraded_reason: str | None = None
    skipped: str | None = None
    skip_reason: str | None = None
    stats: dict[str, Any] | None = None


@dataclass(frozen=True)
class StageSkip:
    """正常跳过与采集降级跳过均保留可读原因。"""

    code: str
    reason: str
    degraded: bool = False
    review_artifact_id: str | None = None


@dataclass(frozen=True)
class CollectHealth:
    """一次运行内采集健康度: all-failed 终止流水线, partial 只降级。"""

    total: int
    ok_count: int
    failed: dict[str, str]

    @property
    def all_failed(self) -> bool:
        return self.total > 0 and self.ok_count == 0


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
            data={
                "business_date": report_date,
                "since": since.isoformat(),
                "primary_subject_only": bundle.editorial.primary_subject_only,
            },
        )
        if not acquire_lock(session, lock_key=lock_key, run_id=run.id):
            raise RuntimeError(f"lock busy: {lock_key}")
        jobs.start(run)
        # 预演产物独立保存, 避免覆盖正式日报/进度; 数据库仍在结束时回滚。
        run_outputs_root = outputs_root / "dry-run" / run.id if dry_run else outputs_root
        tracker = ProgressTracker(
            run_outputs_root / report_date / club_id / "progress.json",
            run_id=run.id,
            club_id=club_id,
            report_date=report_date,
            stages=STAGES,
        )
        try:
            resume_index = STAGES.index(resume_from) if resume_from in STAGES else 0
            if resume_index and not (
                resume_from == "wechat"
                and (not bundle.wechat.auto_push or not bundle.wechat.enabled)
            ):
                previous = session.scalar(
                    select(JobRun)
                    .where(
                        JobRun.club_id == club_id,
                        JobRun.trigger == "run",
                        JobRun.id != run.id,
                        JobRun.data["business_date"].as_string() == report_date,
                    )
                    .order_by(JobRun.created_at.desc())
                )
                if previous is None or not {
                    "input_news_item_ids",
                    "source_health",
                    "collection_run_id",
                    "since",
                }.issubset(previous.data):
                    raise ValueError("续跑缺少原运行的采集集合/健康度绑定, 请从 collect 完整运行")
                if previous.config_hash != run.config_hash:
                    raise ValueError("配置已变化, 请从 collect 完整运行或固定快照生成新版本")
                run.data = {**previous.data, "resumed_from_run_id": previous.id}
                since = datetime.fromisoformat(str(run.data["since"]))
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
                    outputs_root=run_outputs_root,
                    registry=registry,
                    http=http,
                    tracker=tracker,
                    config_dir=config_dir,
                    dry_run=dry_run,
                )
                outcomes.append(outcome)
                if not outcome.ok:
                    job_status = JobStatus.FAILED
                    break
                if outcome.degraded and job_status == JobStatus.SUCCESS:
                    job_status = JobStatus.PARTIAL_SUCCESS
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
            release_lock(session, lock_key=lock_key, run_id=run.id)
            session.commit()

    execution_report = _write_execution_report(
        run_outputs_root,
        report_date,
        run_id=run.id,
        club_id=club_id,
        status=job_status,
        outcomes=outcomes,
        dry_run=dry_run,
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
    dry_run: bool = False,
) -> StageOutcome:
    stages = StageRunRepository(session)
    stage_run = stages.create(job_run_id=run_id, stage=stage, ordering=STAGES.index(stage))
    stages.start(stage_run)
    started = time.monotonic()
    if stage == "wechat" and dry_run:
        reason = "预演模式不请求微信接口"
        stages.finish(
            stage_run,
            status=StageStatus.SKIPPED,
            stats={"seconds": 0.0, "skipped": "dry_run", "skip_reason": reason},
        )
        return StageOutcome(stage, True, 0.0, None, skipped="dry_run", skip_reason=reason)
    try:
        dispatch_result = _dispatch(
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
    collect_health = dispatch_result if stage == "collect" else None
    if isinstance(collect_health, CollectHealth) and collect_health.all_failed:
        # 全部信源采集失败按阶段失败处理: 终止流水线, Job 记 FAILED, 不产出发布物。
        error = f"全部 {collect_health.total} 个信源采集失败, 终止流水线: " + "; ".join(
            f"{sid}: {err}" for sid, err in collect_health.failed.items()
        )
        stages.finish(
            stage_run,
            status=StageStatus.FAILED,
            error_message=error,
            stats={"seconds": round(time.monotonic() - started, 3)},
        )
        return StageOutcome(stage, False, time.monotonic() - started, error)
    if isinstance(dispatch_result, StageSkip):
        seconds = time.monotonic() - started
        stages.finish(
            stage_run,
            status=StageStatus.SKIPPED,
            stats={
                "seconds": round(seconds, 3),
                "skipped": dispatch_result.code,
                "skip_reason": dispatch_result.reason,
                "degraded": dispatch_result.degraded,
                **(
                    {"review_artifact_id": dispatch_result.review_artifact_id}
                    if dispatch_result.review_artifact_id
                    else {}
                ),
            },
        )
        return StageOutcome(
            stage,
            True,
            seconds,
            None,
            degraded=dispatch_result.degraded,
            degraded_reason=dispatch_result.reason if dispatch_result.degraded else None,
            skipped=dispatch_result.code,
            skip_reason=dispatch_result.reason,
            stats=(
                {"review_artifact_id": dispatch_result.review_artifact_id}
                if dispatch_result.review_artifact_id
                else None
            ),
        )
    stats = {"seconds": round(time.monotonic() - started, 3)}
    if isinstance(dispatch_result, dict):
        stats.update(dispatch_result)
    stages.finish(
        stage_run,
        status=StageStatus.SUCCESS,
        stats=stats,
    )
    degraded_reason = _degraded_reason(stage, dispatch_result)
    return StageOutcome(
        stage,
        True,
        time.monotonic() - started,
        None,
        degraded=degraded_reason is not None,
        degraded_reason=degraded_reason,
        stats=stats,
    )


def _degraded_reason(stage: str, dispatch_result: object) -> str | None:
    """从采集阶段返回值提取降级说明。"""
    if stage == "collect" and isinstance(dispatch_result, CollectHealth):
        if dispatch_result.failed:
            failed_desc = ", ".join(dispatch_result.failed)
            failed_count = len(dispatch_result.failed)
            return f"{failed_count}/{dispatch_result.total} 个信源采集失败({failed_desc})"
        return None
    if stage == "edit" and isinstance(dispatch_result, dict) and dispatch_result.get("failed"):
        return f"{dispatch_result['failed']} 篇中文编辑失败"
    return None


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
) -> object:
    """collect 返回健康度, wechat 返回草稿回执或 StageSkip。"""
    if stage == "collect":
        return asyncio.run(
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
        summary = edit_stories(
            session,
            club_id=club_id,
            since=since,
            news_item_ids=_run_input_ids(session, run_id),
            club=next(club for club in bundle.clubs if club.id == club_id),
            primary_subject_only=bundle.editorial.primary_subject_only,
            provider=build_polish_provider(
                bundle.ai.for_translation(),
                system_prompt=resolve_polish_system_prompt(bundle.prompts),
            ),
        )
        return {
            "edited": summary.edited,
            "failed": summary.failed,
            "failure_details": summary.failure_details,
        }

    elif stage == "report":
        edition = _compose_default_edition(
            session,
            bundle=bundle,
            club_id=club_id,
            report_date=report_date,
            since=since,
            outputs_root=outputs_root,
            run_id=run_id,
            news_item_ids=_run_input_ids(session, run_id),
        )
        frozen_snapshot = session.get(InputSnapshotRecord, edition.input_snapshot_id)
        assert frozen_snapshot is not None
        record, _paths = build_daily_report(
            session,
            club_id=club_id,
            report_date=report_date,
            outputs_root=outputs_root,
            since=since,
            news_item_ids=_run_input_ids(session, run_id),
            primary_subject_only=bundle.editorial.primary_subject_only,
            snapshot_payload=frozen_snapshot.payload,
        )
        session.flush()
        run = session.get(JobRun, run_id)
        assert run is not None
        run.data = {
            **run.data,
            "edition_id": edition.id,
            "input_snapshot_id": edition.input_snapshot_id,
        }
        render_cards(record.data, outputs_root / report_date / club_id / "cards")
        return _write_content_coverage(session, run, edition, outputs_root)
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
            return StageSkip("auto_push_disabled", "auto_push=false, 未启用自动上传草稿")
        if not bundle.wechat.enabled:
            return StageSkip("wechat_disabled", "enabled=false, 公众号接入已关闭")
        client = WechatClient(bundle.wechat)
        try:
            if not client.configured:
                return StageSkip("missing_credentials", "未配置公众号密钥环境变量, 未上传草稿")
        finally:
            client.close()
        run = session.get(JobRun, run_id)
        assert run is not None
        edition_id = run.data.get("edition_id")
        bound_edition = session.get(EditionRunRecord, str(edition_id)) if edition_id else None
        if bound_edition is None:
            raise RuntimeError("未找到与本次运行绑定的 Edition, 禁止推送当日其他版本")
        if bound_edition.club_id != club_id or bound_edition.business_date != report_date:
            raise RuntimeError("Edition 与本次运行范围不一致")
        coverage = run.data.get("content_coverage", {})
        if coverage.get("scope_unreviewed_count", 0):
            return StageSkip(
                "scope_review_incomplete", "存在主体范围审核未完成的稿件", degraded=True
            )
        if bundle.ai.for_translation().provider != "mock" and coverage.get("untranslated_count", 0):
            return StageSkip("editing_incomplete", "存在中文编辑未完成的入选稿件", degraded=True)
        if coverage.get("selected_count") == 0:
            return StageSkip("no_publishable_news", "本次没有可推送的新闻")
        wechat_config_root = config_dir or Path(os.getenv("CLUB_NEWS_CONFIG_DIR", "config"))
        try:
            return push_edition_draft(
                session,
                edition_id=bound_edition.id,
                config=bundle.wechat,
                config_root=wechat_config_root,
                outputs_root=outputs_root,
                review_bundle=bundle,
            )
        except DraftReviewBlocked as exc:
            return StageSkip(
                f"draft_review_{exc.report['status']}",
                str(exc),
                degraded=True,
                review_artifact_id=exc.report["artifact_id"],
            )
    return None


def _compose_default_edition(
    session: Session,
    *,
    bundle: ConfigBundle,
    club_id: str,
    report_date: str,
    since: datetime | None,
    outputs_root: Path,
    run_id: str,
    news_item_ids: list[str],
) -> EditionRunRecord:
    """run 的 report 阶段兼容产出默认 Edition, 供后续渠道(公众号)推送。"""
    snapshot = prepare_snapshot(
        session,
        bundle,
        club_id=club_id,
        business_date=report_date,
        since=since,
        source_run_id=run_id,
        news_item_ids=news_item_ids,
    )
    edition = compose_edition(
        session,
        club_id=club_id,
        business_date=report_date,
        since=since,
        outputs_root=outputs_root,
        profile_id=bundle.editorial.default_profile,
        source_run_id=run_id,
        news_item_ids=news_item_ids,
        config_hash=config_hash(bundle),
        authority_source_ids=_authority_sources(bundle),
        editorial=bundle.editorial,
        input_snapshot_id=snapshot.id,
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
    return edition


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
) -> CollectHealth:
    sources = [source for source in bundle.sources if source.enabled and source.club_id == club_id]
    failed: dict[str, str] = {}
    ok_count = 0
    input_ids: set[str] = set()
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
            repository = NewsItemRepository(session)
            repository.upsert(result.items)
            collected_ids = repository.ids_for(result.items)
            for artifact in result.artifacts:
                RetrievedArtifactRepository(session).create(source_id=source.id, artifact=artifact)
            source_runs.finish(
                source_run,
                status=SourceStatus.SUCCESS,
                fetched_count=len(result.items),
                stats={"news_item_ids": collected_ids},
            )
            tracker.finish_source(source.id, ok=True, items=len(result.items))
            input_ids.update(collected_ids)
            ok_count += 1
        except SourceError as exc:
            source_runs.finish(
                source_run,
                status=SourceStatus.FAILED,
                error_message=str(exc),
            )
            tracker.finish_source(source.id, ok=False, error=str(exc))
            failed[source.id] = str(exc)
        except Exception as exc:
            source_runs.finish(
                source_run,
                status=SourceStatus.FAILED,
                error_message=str(exc),
            )
            tracker.finish_source(source.id, ok=False, error=str(exc))
            failed[source.id] = str(exc)
    run = session.get(JobRun, run_id)
    assert run is not None
    run.data = {
        **run.data,
        "input_news_item_ids": sorted(input_ids),
        "collection_run_id": run_id,
        "source_health": {"total": len(sources), "ok_count": ok_count, "failed": failed},
    }
    return CollectHealth(total=len(sources), ok_count=ok_count, failed=failed)


def _run_input_ids(session: Session, run_id: str) -> list[str]:
    run = session.get(JobRun, run_id)
    if run is None or "input_news_item_ids" not in run.data:
        raise RuntimeError("运行缺少确切采集输入, 禁止回退全库组稿")
    return [str(value) for value in run.data["input_news_item_ids"]]


def _write_content_coverage(
    session: Session, run: JobRun, edition: EditionRunRecord, outputs_root: Path
) -> dict[str, Any]:
    """记录采集→Story→Edition 每条去向; 保持运行与确切版本绑定。"""
    from club_news.storage.models import (
        EditionItemRecord,
        EditionModuleRecord,
        NewsItemRecord,
        StoryDecisionRecord,
        StoryMemberRecord,
        StoryRecord,
    )

    edition_dir = (
        outputs_root
        / edition.business_date
        / edition.club_id
        / "editions"
        / edition.profile_id
        / edition.id
    )
    selection = json.loads((edition_dir / "selection.json").read_text(encoding="utf-8"))
    selected = {
        row.story_id
        for row in session.scalars(
            select(EditionItemRecord)
            .join(EditionModuleRecord)
            .where(EditionModuleRecord.edition_id == edition.id)
        )
    }
    choices = {item["story_id"]: item for item in selection["items"]}
    since = datetime.fromisoformat(run.data["since"]) if run.data.get("since") else None
    entries: list[dict[str, Any]] = []
    for item in session.scalars(
        select(NewsItemRecord).where(NewsItemRecord.id.in_(_run_input_ids(session, run.id)))
    ):
        memberships = list(
            session.scalars(
                select(StoryMemberRecord).where(StoryMemberRecord.news_item_id == item.id)
            )
        )
        story_ids = [member.story_id for member in memberships]
        choice = next((choices[sid] for sid in story_ids if sid in choices), None)
        decision = session.scalar(
            select(StoryDecisionRecord).where(StoryDecisionRecord.story_id.in_(story_ids))
        )
        story = session.get(StoryRecord, story_ids[0]) if story_ids else None
        relevance = story.data.get("club_relevance") if story else None
        entries.append(
            {
                "news_item_id": item.id,
                "source_id": item.source_id,
                "url": item.url,
                "title": item.title,
                "story_ids": story_ids,
                "selected": any(sid in selected for sid in story_ids),
                "reason": choice["reason"]
                if choice
                else (
                    "outside_publication_window"
                    if since and (item.published_at or item.collected_at) < since
                    else "out_of_scope"
                    if relevance and relevance.get("in_scope") is False
                    else "scope_unreviewed"
                    if run.data.get("primary_subject_only") and not relevance
                    else "hold"
                    if decision and decision.publish_level == "hold"
                    else "not_eligible"
                ),
                "club_relevance": relevance,
                "scoring": decision.explanation if decision else None,
            }
        )
    untranslated = sum(
        not bool(story.title_zh and story.body_zh and story.edit_status == "translated")
        for story in session.scalars(select(StoryRecord).where(StoryRecord.id.in_(selected)))
    )
    summary = {
        "edition_id": edition.id,
        "collected_count": len(entries),
        "candidate_count": selection["candidate_count"],
        "selected_count": len(selected),
        "untranslated_count": untranslated,
        "scope_unreviewed_count": sum(entry["reason"] == "scope_unreviewed" for entry in entries),
    }
    folder = outputs_root / edition.business_date / edition.club_id
    path = folder / f"content-coverage-{run.id}.json"
    path.write_text(
        json.dumps({**summary, "run_id": run.id, "items": entries}, ensure_ascii=False, indent=2)
        + "\n",
        encoding="utf-8",
    )
    (folder / "content-coverage.json").write_bytes(path.read_bytes())
    run.data = {**run.data, "content_coverage": summary}
    return {**summary, "coverage_path": str(path)}


def _write_execution_report(
    outputs_root: Path,
    report_date: str,
    *,
    run_id: str,
    club_id: str,
    status: JobStatus,
    outcomes: list[StageOutcome],
    dry_run: bool = False,
) -> Path:
    out_dir = outputs_root / report_date / club_id
    out_dir.mkdir(parents=True, exist_ok=True)
    path = out_dir / "execution-report.json"
    payload = {
        "run_id": run_id,
        "club_id": club_id,
        "report_date": report_date,
        "status": status.value,
        "dry_run": dry_run,
        "wechat_skipped": any(outcome.name == "wechat" and outcome.skipped for outcome in outcomes),
        "stages": [
            {
                "name": outcome.name,
                "ok": outcome.ok,
                "seconds": round(outcome.seconds, 3),
                "error": outcome.error,
                "degraded": outcome.degraded,
                "degraded_reason": outcome.degraded_reason,
                "skipped": outcome.skipped,
                "skip_reason": outcome.skip_reason,
                "stats": outcome.stats,
            }
            for outcome in outcomes
        ],
    }
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return path
