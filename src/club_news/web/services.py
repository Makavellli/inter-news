"""控制台查询服务与受控操作执行器。"""

from __future__ import annotations

import asyncio
import contextlib
import json
from collections.abc import Callable, Sequence
from dataclasses import asdict, is_dataclass
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any, TypeVar
from zoneinfo import ZoneInfo

from pydantic import BaseModel
from sqlalchemy import case, exists, func, select
from sqlalchemy.orm import Session, sessionmaker

from club_news import __version__
from club_news.ai.factory import build_polish_provider
from club_news.ai.polish import resolve_polish_system_prompt
from club_news.ai.providers import MockProvider
from club_news.config.loader import load_config
from club_news.config.models import ConfigBundle
from club_news.config.overrides import parse_override_spec
from club_news.config.redaction import redact
from club_news.jobs.runner import run_pipeline
from club_news.pipeline.classify import classify_stories
from club_news.pipeline.clusterer import cluster_stories, update_story_lifecycle
from club_news.pipeline.collector import collect_club, config_hash
from club_news.pipeline.compose import compose_edition, load_edition_spec, render_edition_artifact
from club_news.pipeline.context import apply_context_override, build_editorial_contexts
from club_news.pipeline.coverage import prepare_snapshot
from club_news.pipeline.deduper import dedupe_club
from club_news.pipeline.discovery import add_candidate, approve_candidate, scan_source_candidates
from club_news.pipeline.editor import edit_stories
from club_news.pipeline.evaluate import EvaluationInputs, compute_metrics, save_evaluation
from club_news.pipeline.experiment import (
    decide_experiment,
    run_experiment,
    write_comparison_report,
)
from club_news.pipeline.facts import build_facts
from club_news.pipeline.health import snapshot_source_health
from club_news.pipeline.match import (
    add_callup,
    add_lineup_rows,
    add_squad_membership,
    upsert_fixture,
)
from club_news.pipeline.normalizer import normalize_club
from club_news.pipeline.provenance import analyze_provenance
from club_news.pipeline.rank import rank_stories
from club_news.pipeline.reliability import compute_reliability_snapshots
from club_news.pipeline.report import build_daily_report
from club_news.pipeline.review import add_review_action
from club_news.pipeline.scorer import score_stories
from club_news.pipeline.snapshot import snapshot_content_hash
from club_news.pipeline.transfer import compute_probability, extract_transfer_claims, record_outcome
from club_news.sources import build_default_registry
from club_news.sources.http import HttpClient
from club_news.storage.migrations import current_revision, upgrade_to_head
from club_news.storage.models import (
    AuditEventRecord,
    EditionItemRecord,
    EditionModuleRecord,
    EditionRunRecord,
    EditorialContextRecord,
    ExperimentRunRecord,
    FactEvidenceRecord,
    FactRecord,
    FixtureRecord,
    InputSnapshotRecord,
    JobLockRecord,
    JobRun,
    NationalTeamCallupRecord,
    NewsItemRecord,
    OperationEventRecord,
    OperationRequestRecord,
    ProvenanceEdgeRecord,
    PublicationRecord,
    QualityEvaluationRecord,
    RankDecisionRecord,
    ReliabilitySnapshotRecord,
    RenderArtifactRecord,
    ReviewActionRecord,
    SourceCandidateRecord,
    SourceHealthSnapshotRecord,
    SourceRun,
    StageRun,
    StoryClassificationRecord,
    StoryDecisionRecord,
    StoryMemberRecord,
    StoryRecord,
    TransferCaseRecord,
    TransferClaimOutcomeRecord,
    TransferClaimRecord,
    TransferProbabilitySnapshotRecord,
    utcnow,
)
from club_news.web.capabilities import OPERATION_MAP, STAGE_MAP
from club_news.wechat.client import WechatClient
from club_news.wechat.publisher import (
    delete_edition_draft,
    publish_edition_draft,
    push_edition_draft,
)
from club_news.wechat.review import list_draft_reviews

T = TypeVar("T")


def serialize(value: Any) -> Any:
    if value is None or isinstance(value, str | int | float | bool):
        return value
    if isinstance(value, datetime):
        return value.isoformat()
    if isinstance(value, Path):
        return str(value)
    if isinstance(value, BaseModel):
        return value.model_dump(mode="json")
    if is_dataclass(value) and not isinstance(value, type):
        return serialize(asdict(value))
    if isinstance(value, dict):
        return {str(key): serialize(item) for key, item in value.items()}
    if isinstance(value, Sequence) and not isinstance(value, str | bytes | bytearray):
        return [serialize(item) for item in value]
    table = getattr(value, "__table__", None)
    if table is not None:
        return {column.name: serialize(getattr(value, column.name)) for column in table.columns}
    return str(value)


class ConsoleService:
    def __init__(
        self,
        *,
        config_dir: Path,
        session_factory: sessionmaker[Session],
        outputs_root: Path,
        database_url: str,
    ) -> None:
        self.config_dir = config_dir
        self.session_factory = session_factory
        self.outputs_root = outputs_root.resolve()
        self.database_url = database_url

    def bundle(self) -> ConfigBundle:
        return load_config(self.config_dir)

    def meta(self) -> dict[str, Any]:
        bundle = self.bundle()
        with self.session_factory() as session:
            counts = {
                "news_items": session.scalar(select(func.count()).select_from(NewsItemRecord)) or 0,
                "stories": session.scalar(select(func.count()).select_from(StoryRecord)) or 0,
                "facts": session.scalar(select(func.count()).select_from(FactRecord)) or 0,
                "editions": session.scalar(select(func.count()).select_from(EditionRunRecord)) or 0,
            }
        return {
            "version": __version__,
            "database_revision": current_revision(self.database_url),
            "config_hash": config_hash(bundle),
            "environment": bundle.app.environment,
            "default_club": bundle.app.default_club,
            "clubs": [serialize(club) for club in bundle.clubs if club.enabled],
            "stages": [serialize(stage) for stage in STAGE_MAP.values()],
            "operations": [serialize(operation) for operation in OPERATION_MAP.values()],
            "feature_flags": {
                "publishing": False,
                "config_write": False,
                "remote_access": False,
                "required_source_gate": False,
            },
            "counts": counts,
            "known_limits": [
                "required Source 的 DEGRADED 发布闸门尚未实现",
                "run --dry-run 仍可能写入渲染文件",
                "report 与 cards 存在兼容期重复渲染",
                "排序、转会概率和可靠度仍需影子运行校准",
            ],
        }

    def dashboard(self, club_id: str, business_date: str) -> dict[str, Any]:
        with self.session_factory() as session:
            latest_run = session.scalar(
                select(JobRun)
                .where(JobRun.club_id == club_id)
                .order_by(JobRun.created_at.desc())
                .limit(1)
            )
            latest_quality = session.scalar(
                select(QualityEvaluationRecord)
                .where(QualityEvaluationRecord.club_id == club_id)
                .order_by(QualityEvaluationRecord.report_date.desc())
                .limit(1)
            )
            contexts = list(
                session.scalars(
                    select(EditorialContextRecord)
                    .where(
                        EditorialContextRecord.club_id == club_id,
                        EditorialContextRecord.business_date == business_date,
                    )
                    .order_by(EditorialContextRecord.weight.desc())
                )
            )
            health = self._latest_per_key(
                session,
                SourceHealthSnapshotRecord,
                SourceHealthSnapshotRecord.source_id,
                SourceHealthSnapshotRecord.created_at,
                SourceHealthSnapshotRecord.club_id == club_id,
            )
            counts = {
                "news_items": session.scalar(
                    select(func.count())
                    .select_from(NewsItemRecord)
                    .where(NewsItemRecord.club_id == club_id)
                )
                or 0,
                "stories": session.scalar(
                    select(func.count())
                    .select_from(StoryRecord)
                    .where(StoryRecord.club_id == club_id)
                )
                or 0,
                "facts": session.scalar(
                    select(func.count())
                    .select_from(FactRecord)
                    .where(FactRecord.club_id == club_id)
                )
                or 0,
                "ranked": session.scalar(
                    select(func.count())
                    .select_from(RankDecisionRecord)
                    .where(
                        RankDecisionRecord.club_id == club_id,
                        RankDecisionRecord.business_date == business_date,
                    )
                )
                or 0,
                "editions": session.scalar(
                    select(func.count())
                    .select_from(EditionRunRecord)
                    .where(
                        EditionRunRecord.club_id == club_id,
                        EditionRunRecord.business_date == business_date,
                    )
                )
                or 0,
            }
            stages = self._run_stages(session, latest_run.id) if latest_run is not None else []
            source_runs = (
                self._source_runs(session, latest_run.id) if latest_run is not None else []
            )
            delivery_recovery = list(
                session.scalars(
                    select(OperationRequestRecord)
                    .where(
                        OperationRequestRecord.club_id == club_id,
                        OperationRequestRecord.actor == "wechat-recovery",
                        OperationRequestRecord.status.in_(("queued", "running", "failed")),
                    )
                    .order_by(OperationRequestRecord.requested_at.desc())
                    .limit(20)
                )
            )
        return {
            "club_id": club_id,
            "business_date": business_date,
            "latest_run": serialize(latest_run),
            "stages": stages,
            "source_runs": source_runs,
            "delivery_recovery": serialize(delivery_recovery),
            "contexts": serialize(contexts),
            "source_health": serialize(health),
            "quality": serialize(latest_quality),
            "counts": counts,
        }

    def list_runs(self, club_id: str | None, page: int, page_size: int) -> dict[str, Any]:
        with self.session_factory() as session:
            filters = [JobRun.club_id == club_id] if club_id else []
            total = session.scalar(select(func.count()).select_from(JobRun).where(*filters)) or 0
            rows = list(
                session.scalars(
                    select(JobRun)
                    .where(*filters)
                    .order_by(JobRun.created_at.desc())
                    .offset((page - 1) * page_size)
                    .limit(page_size)
                )
            )
        return {"items": serialize(rows), "total": total, "page": page, "page_size": page_size}

    def run_detail(self, run_id: str) -> dict[str, Any] | None:
        with self.session_factory() as session:
            run = session.get(JobRun, run_id)
            if run is None:
                return None
            stages = self._run_stages(session, run_id)
            sources = self._source_runs(session, run_id)
        return {"run": serialize(run), "stages": stages, "source_runs": sources}

    def _run_stages(self, session: Session, run_id: str) -> list[dict[str, Any]]:
        rows = list(
            session.scalars(
                select(StageRun).where(StageRun.job_run_id == run_id).order_by(StageRun.ordering)
            )
        )
        result: list[dict[str, Any]] = []
        for row in rows:
            item = serialize(row)
            item["capability"] = serialize(STAGE_MAP.get(row.stage))
            if row.stage == "wechat" and row.status == "success":
                if row.stats.get("skipped"):
                    item["display_status"] = "skipped"
                elif not row.stats.get("draft_media_id"):
                    item["display_status"] = "unverified"
                    item["status_note"] = "历史节点未记录草稿回执, 请核对公众号草稿推送记录"
            if row.stage == "wechat" and row.status in ("failed", "skipped"):
                run = session.get(JobRun, run_id)
                edition_id = run.data.get("edition_id") if run else None
                publication = (
                    session.scalar(
                        select(PublicationRecord).where(
                            PublicationRecord.edition_id == edition_id,
                            PublicationRecord.channel_id == "wechat",
                        )
                    )
                    if edition_id
                    else None
                )
                if (
                    publication
                    and publication.status in ("pushed", "publishing", "published")
                    and publication.external_id
                ):
                    item["status_note"] = (
                        "该版本后续已有草稿上传回执, 本次运行的失败或跳过记录保留; "
                        "当前结果请看公众号草稿页"
                    )
                    item["current_delivery"] = {
                        "status": publication.status,
                        "updated_at": serialize(publication.updated_at),
                    }
            result.append(item)
        return result

    def _source_runs(self, session: Session, run_id: str) -> list[dict[str, Any]]:
        value = serialize(
            list(
                session.scalars(
                    select(SourceRun)
                    .where(SourceRun.job_run_id == run_id)
                    .order_by(SourceRun.created_at)
                )
            )
        )
        return list(value)

    def list_stories(
        self,
        club_id: str,
        page: int,
        page_size: int,
        scope: str = "publishable",
    ) -> dict[str, Any]:
        with self.session_factory() as session:
            base = select(StoryRecord).where(StoryRecord.club_id == club_id)
            if scope == "publishable":
                if self.bundle().editorial.primary_subject_only:
                    base = base.where(
                        StoryRecord.data["club_relevance"]["in_scope"].as_boolean().is_(True)
                    )
                base = base.where(
                    exists().where(
                        StoryDecisionRecord.story_id == StoryRecord.id,
                        StoryDecisionRecord.publish_level.in_(("main", "news", "brief")),
                    )
                )
            elif scope == "hold":
                base = base.where(
                    exists().where(
                        StoryDecisionRecord.story_id == StoryRecord.id,
                        StoryDecisionRecord.publish_level == "hold",
                    )
                )
            elif scope == "translated":
                base = base.where(StoryRecord.edit_status == "translated")
            total = session.scalar(select(func.count()).select_from(base.subquery())) or 0
            member_times = (
                select(
                    StoryMemberRecord.story_id.label("story_id"),
                    func.max(NewsItemRecord.published_at).label("published_at"),
                    func.max(NewsItemRecord.collected_at).label("collected_at"),
                )
                .join(NewsItemRecord, NewsItemRecord.id == StoryMemberRecord.news_item_id)
                .where(NewsItemRecord.club_id == club_id)
                .group_by(StoryMemberRecord.story_id)
                .subquery()
            )
            stmt = (
                select(StoryRecord, member_times.c.published_at, member_times.c.collected_at)
                .outerjoin(member_times, member_times.c.story_id == StoryRecord.id)
                .where(StoryRecord.club_id == club_id)
            )
            if scope == "publishable":
                if self.bundle().editorial.primary_subject_only:
                    stmt = stmt.where(
                        StoryRecord.data["club_relevance"]["in_scope"].as_boolean().is_(True)
                    )
                stmt = stmt.where(
                    exists().where(
                        StoryDecisionRecord.story_id == StoryRecord.id,
                        StoryDecisionRecord.publish_level.in_(("main", "news", "brief")),
                    )
                )
            elif scope == "hold":
                stmt = stmt.where(
                    exists().where(
                        StoryDecisionRecord.story_id == StoryRecord.id,
                        StoryDecisionRecord.publish_level == "hold",
                    )
                )
            elif scope == "translated":
                stmt = stmt.where(StoryRecord.edit_status == "translated")
            rows = list(
                session.execute(
                    stmt.order_by(
                        case((member_times.c.published_at.is_(None), 1), else_=0),
                        member_times.c.published_at.desc(),
                        member_times.c.collected_at.desc(),
                        StoryRecord.created_at.desc(),
                    )
                    .offset((page - 1) * page_size)
                    .limit(page_size)
                ).all()
            )
            story_ids = [row[0].id for row in rows]
            decisions = self._map_latest(
                session,
                StoryDecisionRecord,
                StoryDecisionRecord.story_id,
                StoryDecisionRecord.decided_at,
                story_ids,
            )
            classes = self._map_latest(
                session,
                StoryClassificationRecord,
                StoryClassificationRecord.story_id,
                StoryClassificationRecord.created_at,
                story_ids,
            )
            result = []
            for story, published_at, collected_at in rows:
                item = serialize(story)
                item["published_at"] = serialize(published_at)
                item["collected_at"] = serialize(collected_at)
                item["decision"] = serialize(decisions.get(story.id))
                item["classification"] = serialize(classes.get(story.id))
                result.append(item)
        return {
            "items": result,
            "total": total,
            "page": page,
            "page_size": page_size,
            "scope": scope,
        }

    def story_detail(self, story_id: str) -> dict[str, Any] | None:
        with self.session_factory() as session:
            story = session.get(StoryRecord, story_id)
            if story is None:
                return None
            members = list(
                session.scalars(
                    select(StoryMemberRecord).where(StoryMemberRecord.story_id == story_id)
                )
            )
            item_ids = [member.news_item_id for member in members]
            items = (
                list(session.scalars(select(NewsItemRecord).where(NewsItemRecord.id.in_(item_ids))))
                if item_ids
                else []
            )
            provenance = (
                list(
                    session.scalars(
                        select(ProvenanceEdgeRecord).where(
                            ProvenanceEdgeRecord.news_item_id.in_(item_ids)
                        )
                    )
                )
                if item_ids
                else []
            )
            facts = list(session.scalars(select(FactRecord).where(FactRecord.story_id == story_id)))
            fact_ids = [fact.id for fact in facts]
            evidence = (
                list(
                    session.scalars(
                        select(FactEvidenceRecord).where(FactEvidenceRecord.fact_id.in_(fact_ids))
                    )
                )
                if fact_ids
                else []
            )
            decision = session.scalar(
                select(StoryDecisionRecord)
                .where(StoryDecisionRecord.story_id == story_id)
                .order_by(StoryDecisionRecord.decided_at.desc())
                .limit(1)
            )
            classification = session.scalar(
                select(StoryClassificationRecord)
                .where(StoryClassificationRecord.story_id == story_id)
                .order_by(StoryClassificationRecord.created_at.desc())
                .limit(1)
            )
            ranks = list(
                session.scalars(
                    select(RankDecisionRecord)
                    .where(RankDecisionRecord.story_id == story_id)
                    .order_by(RankDecisionRecord.created_at.desc())
                )
            )
            reviews = list(
                session.scalars(
                    select(ReviewActionRecord)
                    .where(ReviewActionRecord.story_id == story_id)
                    .order_by(ReviewActionRecord.created_at.desc())
                )
            )
        return {
            "story": serialize(story),
            "members": serialize(members),
            "news_items": serialize(items),
            "provenance": serialize(provenance),
            "facts": serialize(facts),
            "fact_evidence": serialize(evidence),
            "decision": serialize(decision),
            "classification": serialize(classification),
            "ranks": serialize(ranks),
            "reviews": serialize(reviews),
        }

    def list_editions(
        self, club_id: str, business_date: str | None, *, include_wechat_review: bool = False
    ) -> list[dict[str, Any]]:
        with self.session_factory() as session:
            filters = [EditionRunRecord.club_id == club_id]
            if business_date:
                filters.append(EditionRunRecord.business_date == business_date)
            rows = list(
                session.scalars(
                    select(EditionRunRecord)
                    .where(*filters)
                    .order_by(EditionRunRecord.created_at.desc())
                )
            )
            values: list[dict[str, Any]] = serialize(rows)
            if include_wechat_review:
                for value in values:
                    reviews = list_draft_reviews(session, value["id"])
                    value["wechat_review"] = reviews[0] if reviews else None
                    value["wechat_review_history"] = reviews[1:]
            return values

    def list_publications(self, club_id: str, business_date: str | None) -> list[dict[str, Any]]:
        """按俱乐部列出公众号草稿推送记录, 最新在前。"""
        with self.session_factory() as session:
            filters = [PublicationRecord.club_id == club_id]
            if business_date:
                filters.append(PublicationRecord.business_date == business_date)
            rows = list(
                session.scalars(
                    select(PublicationRecord)
                    .where(*filters)
                    .order_by(PublicationRecord.created_at.desc())
                )
            )
        values: list[dict[str, Any]] = serialize(rows)
        for value in values:
            if value["status"] == "pushed" and not value["payload"].get(
                "delivery_verification", {}
            ).get("passed"):
                value["display_status"] = "unverified"
        return values

    def edition_detail(self, edition_id: str) -> dict[str, Any] | None:
        with self.session_factory() as session:
            edition = session.get(EditionRunRecord, edition_id)
            if edition is None:
                return None
            modules = list(
                session.scalars(
                    select(EditionModuleRecord)
                    .where(EditionModuleRecord.edition_id == edition_id)
                    .order_by(EditionModuleRecord.position)
                )
            )
            module_ids = [module.id for module in modules]
            items = (
                list(
                    session.scalars(
                        select(EditionItemRecord)
                        .where(EditionItemRecord.edition_module_id.in_(module_ids))
                        .order_by(EditionItemRecord.position)
                    )
                )
                if module_ids
                else []
            )
            renders = list(
                session.scalars(
                    select(RenderArtifactRecord)
                    .where(RenderArtifactRecord.edition_id == edition_id)
                    .order_by(RenderArtifactRecord.created_at.desc())
                )
            )
        grouped = []
        for module in modules:
            grouped.append(
                {
                    "module": serialize(module),
                    "items": serialize(
                        [item for item in items if item.edition_module_id == module.id]
                    ),
                }
            )
        return {"edition": serialize(edition), "modules": grouped, "renders": serialize(renders)}

    def artifact_path(self, artifact_id: str) -> Path | None:
        with self.session_factory() as session:
            artifact = session.get(RenderArtifactRecord, artifact_id)
            if artifact is None or artifact.status != "done":
                return None
            path = Path(artifact.path).resolve()
        try:
            path.relative_to(self.outputs_root)
        except ValueError:
            return None
        return path if path.is_file() else None

    def configuration(self) -> dict[str, Any]:
        bundle = self.bundle()
        return {
            "effective": redact(bundle.model_dump(mode="json")),
            "schema": bundle.model_json_schema(),
            "hash": config_hash(bundle),
            "source_files": sorted(path.name for path in self.config_dir.glob("*.yaml")),
            "mode": "read_only",
        }

    def list_sources(self, club_id: str | None = None) -> dict[str, Any]:
        bundle = self.bundle()
        selected_club = club_id or bundle.app.default_club or bundle.clubs[0].id
        with self.session_factory() as session:
            health = self._latest_per_key(
                session,
                SourceHealthSnapshotRecord,
                SourceHealthSnapshotRecord.source_id,
                SourceHealthSnapshotRecord.created_at,
                SourceHealthSnapshotRecord.club_id == selected_club,
            )
            candidates = list(
                session.scalars(
                    select(SourceCandidateRecord)
                    .where(SourceCandidateRecord.club_id == selected_club)
                    .order_by(SourceCandidateRecord.created_at.desc())
                )
            )
            reliability = list(
                session.scalars(
                    select(ReliabilitySnapshotRecord)
                    .where(ReliabilitySnapshotRecord.club_id == selected_club)
                    .order_by(ReliabilitySnapshotRecord.created_at.desc())
                    .limit(50)
                )
            )
        return {
            "sources": serialize(
                [source for source in bundle.sources if source.club_id == selected_club]
            ),
            "health": serialize(health),
            "candidates": serialize(candidates),
            "reliability": serialize(reliability),
        }

    def runtime(self, club_id: str, business_date: str) -> dict[str, Any]:
        progress_path = self.outputs_root / business_date / club_id / "progress.json"
        progress: dict[str, Any] | None = None
        if progress_path.is_file():
            try:
                progress = json.loads(progress_path.read_text(encoding="utf-8"))
            except (OSError, json.JSONDecodeError):
                progress = {"status": "unreadable", "path": str(progress_path)}
        with self.session_factory() as session:
            locks = list(
                session.scalars(
                    select(JobLockRecord)
                    .where(JobLockRecord.lock_key.like(f"%{club_id}%"))
                    .order_by(JobLockRecord.locked_at.desc())
                )
            )
            snapshots = list(
                session.scalars(
                    select(InputSnapshotRecord)
                    .where(InputSnapshotRecord.club_id == club_id)
                    .order_by(InputSnapshotRecord.created_at.desc())
                    .limit(50)
                )
            )
        return {
            "progress": serialize(progress),
            "locks": serialize(locks),
            "snapshots": serialize(snapshots),
        }

    def list_transfers(self, club_id: str) -> dict[str, Any]:
        with self.session_factory() as session:
            cases = list(
                session.scalars(
                    select(TransferCaseRecord)
                    .where(TransferCaseRecord.club_id == club_id)
                    .order_by(TransferCaseRecord.updated_at.desc())
                )
            )
            case_ids = [case.id for case in cases]
            claims = (
                list(
                    session.scalars(
                        select(TransferClaimRecord).where(TransferClaimRecord.case_id.in_(case_ids))
                    )
                )
                if case_ids
                else []
            )
            outcomes = (
                list(
                    session.scalars(
                        select(TransferClaimOutcomeRecord).where(
                            TransferClaimOutcomeRecord.case_id.in_(case_ids)
                        )
                    )
                )
                if case_ids
                else []
            )
            probabilities = (
                list(
                    session.scalars(
                        select(TransferProbabilitySnapshotRecord)
                        .where(TransferProbabilitySnapshotRecord.case_id.in_(case_ids))
                        .order_by(TransferProbabilitySnapshotRecord.created_at.desc())
                    )
                )
                if case_ids
                else []
            )
        return {
            "cases": serialize(cases),
            "claims": serialize(claims),
            "outcomes": serialize(outcomes),
            "probabilities": serialize(probabilities),
        }

    def list_matches(self, club_id: str) -> dict[str, Any]:
        with self.session_factory() as session:
            fixtures = list(
                session.scalars(
                    select(FixtureRecord)
                    .where(FixtureRecord.club_id == club_id)
                    .order_by(FixtureRecord.kickoff_at)
                )
            )
            callups = list(
                session.scalars(
                    select(NationalTeamCallupRecord)
                    .where(NationalTeamCallupRecord.club_id == club_id)
                    .order_by(NationalTeamCallupRecord.valid_from.desc())
                )
            )
        return {"fixtures": serialize(fixtures), "callups": serialize(callups)}

    def quality(self, club_id: str) -> dict[str, Any]:
        bundle = self.bundle()
        with self.session_factory() as session:
            evaluations = list(
                session.scalars(
                    select(QualityEvaluationRecord)
                    .where(QualityEvaluationRecord.club_id == club_id)
                    .order_by(QualityEvaluationRecord.report_date)
                )
            )
            experiments = list(
                session.scalars(
                    select(ExperimentRunRecord)
                    .where(ExperimentRunRecord.club_id == club_id)
                    .order_by(ExperimentRunRecord.created_at.desc())
                )
            )
        return {
            "targets": serialize(bundle.quality.targets),
            "evaluations": serialize(evaluations),
            "experiments": serialize(experiments),
        }

    def list_operations(self, page: int, page_size: int) -> dict[str, Any]:
        with self.session_factory() as session:
            total = session.scalar(select(func.count()).select_from(OperationRequestRecord)) or 0
            rows = list(
                session.scalars(
                    select(OperationRequestRecord)
                    .order_by(OperationRequestRecord.requested_at.desc())
                    .offset((page - 1) * page_size)
                    .limit(page_size)
                )
            )
        return {"items": serialize(rows), "total": total, "page": page, "page_size": page_size}

    def operation_detail(self, operation_id: str) -> dict[str, Any] | None:
        with self.session_factory() as session:
            operation = session.get(OperationRequestRecord, operation_id)
            if operation is None:
                return None
            events = list(
                session.scalars(
                    select(OperationEventRecord)
                    .where(OperationEventRecord.operation_request_id == operation_id)
                    .order_by(OperationEventRecord.sequence)
                )
            )
        return {"operation": serialize(operation), "events": serialize(events)}

    def create_operation(self, payload: dict[str, Any]) -> OperationRequestRecord:
        operation_id = str(payload["operation_id"])
        capability = OPERATION_MAP.get(operation_id)
        if capability is None:
            raise ValueError(f"unknown operation: {operation_id}")
        if capability.kind != "command":
            raise ValueError(f"query capability cannot be queued: {operation_id}")
        parameters = payload.get("parameters") or {}
        missing = [
            spec.name
            for spec in capability.parameters
            if spec.required
            and spec.name not in {"club_id", "business_date", "config_dir"}
            and parameters.get(spec.name) in (None, "", [])
        ]
        if missing:
            raise ValueError(f"missing required parameters: {', '.join(missing)}")
        bundle = self.bundle()
        with self.session_factory() as session:
            key = payload.get("idempotency_key")
            if key:
                existing = session.scalar(
                    select(OperationRequestRecord).where(
                        OperationRequestRecord.idempotency_key == key
                    )
                )
                if existing is not None:
                    return existing
            operation = OperationRequestRecord(
                operation_id=operation_id,
                club_id=payload.get("club_id") or bundle.app.default_club,
                business_date=payload.get("business_date"),
                parameters=parameters,
                actor=payload.get("actor") or "local-admin",
                reason=payload.get("reason"),
                idempotency_key=key,
                config_hash=config_hash(bundle),
                status="queued",
            )
            session.add(operation)
            session.flush()
            self._append_event(
                session, operation.id, "queued", message=f"已加入队列: {capability.label}"
            )
            self._audit(session, operation, result="queued")
            session.commit()
            return operation

    def execute_operation(self, operation_id: str) -> None:
        with self.session_factory() as session:
            operation = session.get(OperationRequestRecord, operation_id)
            if operation is None or operation.status != "queued":
                return
            recovery = operation.result.get("recovery")
            if recovery:
                if (
                    recovery.get("next_at")
                    and datetime.fromisoformat(recovery["next_at"]) > utcnow()
                ):
                    return
                if not self.bundle().wechat.recovery_enabled or recovery["attempts"] >= len(
                    recovery["delays"]
                ):
                    operation.status = "failed"
                    operation.error_message = "自动补推已关闭或次数已耗尽"
                    operation.finished_at = utcnow()
                    operation.result = {
                        **operation.result,
                        "recovery": {
                            **recovery,
                            "needs_attention": True,
                            "next_at": None,
                            "in_progress": False,
                        },
                    }
                    self._append_event(
                        session, operation.id, "attention_required", message=operation.error_message
                    )
                    session.commit()
                    return
                operation.result = {
                    **operation.result,
                    "recovery": {
                        **recovery,
                        "attempts": recovery["attempts"] + 1,
                        "in_progress": True,
                    },
                }
            operation.status = "running"
            operation.started_at = utcnow()
            self._append_event(session, operation.id, "running", message="Worker 已开始执行")
            session.commit()
        try:
            result = self._execute(operation_id)
        except Exception as exc:
            with self.session_factory() as session:
                operation = session.get(OperationRequestRecord, operation_id)
                if operation is not None:
                    if operation.status == "queued" and operation.result.get("recovery", {}).get(
                        "next_at"
                    ):
                        self._append_event(
                            session,
                            operation.id,
                            "retry_wait",
                            message="暂时未完成, 已保存进度并安排下一次补推",
                        )
                        session.commit()
                        return
                    operation.status = "failed"
                    operation.error_message = str(exc)
                    operation.finished_at = utcnow()
                    if recovery := operation.result.get("recovery"):
                        operation.result = {
                            **operation.result,
                            "recovery": {
                                **recovery,
                                "needs_attention": True,
                                "next_at": None,
                                "in_progress": False,
                            },
                        }
                    self._append_event(session, operation.id, "failed", message=str(exc))
                    self._audit(session, operation, result="failed", after={"error": str(exc)})
                    session.commit()
            return
        with self.session_factory() as session:
            operation = session.get(OperationRequestRecord, operation_id)
            if operation is not None:
                operation.status = "success"
                operation.result = (
                    {**operation.result, **serialize(result)}
                    if operation.result.get("recovery")
                    else serialize(result)
                )
                operation.error_message = None
                operation.finished_at = utcnow()
                self._append_event(
                    session, operation.id, "success", payload=serialize(result), message="执行完成"
                )
                self._audit(session, operation, result="success", after=serialize(result))
                session.commit()

    def recover_running_operations(self) -> int:
        with self.session_factory() as session:
            rows = list(
                session.scalars(
                    select(OperationRequestRecord).where(OperationRequestRecord.status == "running")
                )
            )
            for row in rows:
                row.status = "queued"
                row.started_at = None
                self._append_event(session, row.id, "requeued", message="服务重启, 操作已重新入队")
            session.commit()
            return len(rows)

    def next_queued_operation(self) -> str | None:
        with self.session_factory() as session:
            rows = session.scalars(
                select(OperationRequestRecord)
                .where(OperationRequestRecord.status == "queued")
                .order_by(OperationRequestRecord.requested_at)
            )
            for row in rows:
                next_at = row.result.get("recovery", {}).get("next_at")
                if not next_at or datetime.fromisoformat(next_at) <= utcnow():
                    return row.id
            return None

    def _execute(self, request_id: str) -> Any:
        with self.session_factory() as session:
            operation = session.get(OperationRequestRecord, request_id)
            if operation is None:
                raise ValueError("operation not found")
            op_id = operation.operation_id
            params = dict(operation.parameters)
            club_id = operation.club_id or self.bundle().app.default_club
            business_date = operation.business_date
            actor = operation.actor
            recovery = operation.result.get("recovery")
        bundle = self.bundle()
        if recovery:
            if (
                Path(recovery["config_root"]).resolve() != self.config_dir.resolve()
                or Path(recovery["outputs_root"]).resolve() != self.outputs_root.resolve()
            ):
                raise ValueError("自动补推的配置或输出目录与当前服务不一致")
            with self.session_factory() as session:
                if (
                    snapshot_content_hash(load_edition_spec(session, params["edition_id"]))
                    != recovery["edition_hash"]
                ):
                    raise ValueError("冻结稿件身份已变化, 拒绝自动补推")
            with WechatClient(bundle.wechat) as client:
                if client.account_fingerprint != recovery["account"]:
                    raise ValueError("公众号账号已变化, 拒绝自动补推")
        if club_id is None:
            raise ValueError("club_id is required")
        date_value = (
            business_date or datetime.now(ZoneInfo(bundle.app.job.timezone)).date().isoformat()
        )
        if op_id == "pipeline.run":
            hours = int(params.get("since_hours") or bundle.app.job.lookback_hours)
            run_result = run_pipeline(
                bundle=bundle,
                club_id=club_id,
                since=datetime.now(UTC) - timedelta(hours=hours),
                report_date=date_value,
                session_factory=self.session_factory,
                outputs_root=self.outputs_root,
                resume_from=params.get("resume_from"),
                dry_run=bool(params.get("dry_run", False)),
                config_dir=self.config_dir,
            )
            return serialize(run_result)
        if op_id == "pipeline.collect":
            hours = int(params.get("since_hours") or bundle.app.job.lookback_hours)
            return serialize(
                asyncio.run(
                    collect_club(
                        bundle=bundle,
                        club_id=club_id,
                        since=datetime.now(UTC) - timedelta(hours=hours),
                        session_factory=self.session_factory,
                        registry=build_default_registry(),
                        http=HttpClient(),
                    )
                )
            )
        if op_id == "source.test":
            source_id = str(params["source_id"])
            source = next((item for item in bundle.sources if item.id == source_id), None)
            if source is None:
                raise ValueError(f"unknown source: {source_id}")
            hours = int(params.get("since_hours", 30))
            collection_result = asyncio.run(
                build_default_registry()
                .resolve(source)
                .collect(source, datetime.now(UTC) - timedelta(hours=hours), HttpClient())
            )
            return {
                "items": serialize(collection_result.items[:20]),
                "count": len(collection_result.items),
                "artifacts": serialize(collection_result.artifacts),
            }
        if op_id == "database.upgrade":
            upgrade_to_head(self.database_url)
            return {"revision": current_revision(self.database_url)}
        with self.session_factory() as session:
            try:
                result = self._execute_in_session(
                    session, op_id, club_id, date_value, params, actor, bundle
                )
            except Exception:
                if op_id in ("wechat.push", "wechat.publish"):
                    # publication_records 的失败审计必须在回滚前落库; 提交失败不掩盖原异常
                    with contextlib.suppress(Exception):
                        session.commit()
                raise
            session.commit()
            return result

    def _execute_in_session(
        self,
        session: Session,
        op_id: str,
        club_id: str,
        date_value: str,
        params: dict[str, Any],
        actor: str,
        bundle: ConfigBundle,
    ) -> Any:
        authority = {source.id for source in bundle.sources if "authority" in source.roles}
        simple: dict[str, Callable[[], Any]] = {
            "pipeline.normalize": lambda: {
                "updated": normalize_club(session, club_id=club_id, rules=bundle.normalization)
            },
            "pipeline.dedupe": lambda: {
                "created": dedupe_club(
                    session, club_id=club_id, rules_version=bundle.normalization.rules_version
                )
            },
            "pipeline.provenance": lambda: dict(
                zip(
                    ("created", "unknown"),
                    analyze_provenance(session, club_id=club_id, reporters=bundle.reporters),
                    strict=True,
                )
            ),
            "pipeline.facts": lambda: dict(
                zip(
                    ("created", "conflicts"),
                    build_facts(session, club_id=club_id, provider=MockProvider()),
                    strict=True,
                )
            ),
            "pipeline.score": lambda: {
                "scored": score_stories(
                    session, club_id=club_id, rules=bundle.scoring, authority_source_ids=authority
                )
            },
            "pipeline.classify": lambda: {
                "classified": classify_stories(
                    session,
                    club_id=club_id,
                    rules=bundle.classification,
                    authority_source_ids=authority,
                )
            },
            "pipeline.rank": lambda: self._rank(session, club_id, date_value, bundle, authority),
            "pipeline.edit": lambda: serialize(
                edit_stories(
                    session,
                    club_id=club_id,
                    provider=build_polish_provider(
                        bundle.ai.for_translation(),
                        system_prompt=resolve_polish_system_prompt(bundle.prompts),
                    ),
                    target_language=bundle.ai.target_language,
                    club=next(club for club in bundle.clubs if club.id == club_id),
                    primary_subject_only=bundle.editorial.primary_subject_only,
                )
            ),
            "health.compute": lambda: {
                "created": snapshot_source_health(
                    session, club_id=club_id, window_hours=int(params.get("window_hours", 24))
                )
            },
            "reliability.compute": lambda: {
                "created": compute_reliability_snapshots(
                    session, club_id=club_id, rules=bundle.reliability
                )
            },
            "discovery.scan": lambda: {
                "created": scan_source_candidates(
                    session, club_id=club_id, limit_items=int(params.get("limit", 200))
                )
            },
            "transfer.extract": lambda: self._transfer(session, club_id, date_value, bundle),
        }
        if op_id in simple:
            return simple[op_id]()
        if op_id == "pipeline.stories":
            created, total = cluster_stories(session, club_id=club_id, rules=bundle.clustering)
            return {
                "created": created,
                "total": total,
                "lifecycle": update_story_lifecycle(
                    session, club_id=club_id, rules=bundle.clustering
                ),
            }
        if op_id == "pipeline.context":
            if params.get("override"):
                apply_context_override(
                    session,
                    club_id=club_id,
                    business_date=date_value,
                    context_id=str(params["override"]),
                    weight=float(params.get("weight", 1.0)),
                    operator=str(params.get("operator") or actor),
                    reason=params.get("reason"),
                    rules=bundle.contexts,
                )
            return serialize(
                build_editorial_contexts(
                    session,
                    club_id=club_id,
                    business_date=date_value,
                    rules=bundle.contexts,
                    match_rules=bundle.match,
                )
            )
        if op_id == "pipeline.report":
            snapshot = prepare_snapshot(
                session,
                bundle,
                club_id=club_id,
                business_date=date_value,
            )
            record, paths = build_daily_report(
                session,
                club_id=club_id,
                report_date=date_value,
                outputs_root=self.outputs_root,
                primary_subject_only=bundle.editorial.primary_subject_only,
                snapshot_payload=snapshot.payload,
            )
            return {"report_id": record.id, "paths": serialize(paths)}
        if op_id == "edition.compose":
            snapshot = prepare_snapshot(
                session,
                bundle,
                club_id=club_id,
                business_date=date_value,
                input_snapshot_id=str(params.get("input_snapshot_id", "latest")),
                as_of=datetime.fromisoformat(str(params["as_of"])) if params.get("as_of") else None,
                input_run_id=params.get("input_run"),
            )
            edition = compose_edition(
                session,
                club_id=club_id,
                business_date=date_value,
                outputs_root=self.outputs_root,
                profile_id=str(params.get("profile") or bundle.editorial.default_profile),
                profile_version=str(params.get("profile_version", "1")),
                input_snapshot_id=snapshot.id,
                config_hash=config_hash(bundle),
                as_of=datetime.fromisoformat(str(params["as_of"])) if params.get("as_of") else None,
                input_run_id=params.get("input_run"),
                authority_source_ids=authority,
                editorial=bundle.editorial,
            )
            return {"edition_id": edition.id}
        if op_id == "edition.render":
            paths = render_edition_artifact(
                session,
                edition_id=str(params["edition_id"]),
                outputs_root=self.outputs_root,
                formats=(str(params.get("format", "markdown")),),
                template_id=str(params.get("template", "daily-clean")),
                templates=bundle.editorial.templates,
            )
            return {"paths": serialize(paths)}
        if op_id == "editorial.review":
            review_row = add_review_action(
                session,
                club_id=club_id,
                business_date=date_value,
                story_id=str(params["story"]),
                action=str(params["action"]).replace("-", "_"),
                module_id=params.get("module"),
                reason=params.get("reason"),
                operator=str(params.get("operator") or actor),
            )
            return {"review_action_id": review_row.id}
        if op_id == "transfer.outcome":
            outcome_row = record_outcome(
                session,
                claim_id=str(params["claim"]),
                outcome_type=str(params["outcome"]),
                operator=str(params.get("operator") or actor),
                reason=params.get("reason"),
            )
            return {"outcome_id": outcome_row.id}
        if op_id == "quality.evaluate":
            inputs = EvaluationInputs(
                gold_count=int(params["gold_count"]),
                captured_count=int(params["captured_count"]),
                overlaps=int(params["overlaps"]),
                duplicate_story_count=int(params.get("duplicate_story_count", 0)),
                fact_errors=int(params.get("fact_errors", 0)),
                serious_errors=int(params.get("serious_errors", 0)),
                note=params.get("note"),
            )
            metrics = compute_metrics(inputs)
            evaluation_row = save_evaluation(
                session, club_id=club_id, report_date=date_value, inputs=inputs, metrics=metrics
            )
            return {"evaluation_id": evaluation_row.id, "metrics": metrics}
        if op_id == "discovery.add":
            candidate_row = add_candidate(
                session,
                club_id=club_id,
                name=str(params["name"]),
                kind=str(params.get("kind", "domain")),
                operator=str(params.get("operator") or actor),
                homepage_url=params.get("homepage"),
            )
            return {"candidate_id": candidate_row.id}
        if op_id == "discovery.approve":
            approved_candidate = approve_candidate(
                session,
                candidate_id=str(params["candidate"]),
                operator=str(params.get("operator") or actor),
                dossier_value=params.get("dossier"),
            )
            return {"candidate_id": approved_candidate.id, "status": approved_candidate.status}
        if op_id == "match.add_fixture":
            fixture_row = upsert_fixture(
                session,
                club_id=club_id,
                competition=str(params["competition"]),
                home_club=str(params["home"]),
                away_club=str(params["away"]),
                kickoff_at=self._parse_datetime(str(params["kickoff"])),
                status=str(params.get("status", "scheduled")),
                home_score=params.get("home_score"),
                away_score=params.get("away_score"),
                round_label=params.get("round_label"),
                external_id=params.get("external_id"),
                source_url=params.get("source_url"),
            )
            return {"fixture_id": fixture_row.id}
        if op_id == "match.add_lineup":
            players = params["players"]
            if isinstance(players, str):
                players = [line for line in players.splitlines() if line.strip()]
            parsed = []
            for entry in players:
                parts = [part.strip() for part in str(entry).split("|")]
                parsed.append(
                    {
                        "player_name": parts[0],
                        "position": parts[1] if len(parts) > 1 and parts[1] else None,
                        "shirt_number": int(parts[2]) if len(parts) > 2 and parts[2] else None,
                        "is_starting": (parts[3] if len(parts) > 3 else "starter") != "bench",
                    }
                )
            return {
                "created": add_lineup_rows(
                    session,
                    fixture_id=str(params["fixture"]),
                    club=str(params["club_side"]),
                    players=parsed,
                    source_url=params.get("source_url"),
                )
            }
        if op_id == "match.add_callup":
            callup_row = add_callup(
                session,
                club_id=club_id,
                player_name=str(params["player"]),
                national_team=str(params["team"]),
                valid_from=self._parse_date(str(params["valid_from"])),
                status=str(params.get("status", "called_up")),
                competition=params.get("competition"),
                valid_to=self._parse_date(str(params["valid_to"]))
                if params.get("valid_to")
                else None,
                source_url=params.get("source_url"),
            )
            return {"callup_id": callup_row.id}
        if op_id == "match.add_squad":
            membership_row = add_squad_membership(
                session,
                club_id=club_id,
                player_name=str(params["player"]),
                valid_from=self._parse_date(str(params["valid_from"])),
                team_scope=str(params.get("scope", "first_team")),
                valid_to=self._parse_date(str(params["valid_to"]))
                if params.get("valid_to")
                else None,
            )
            return {"membership_id": membership_row.id}
        if op_id == "experiment.run":
            result = run_experiment(
                session,
                bundle=bundle,
                club_id=club_id,
                business_date=date_value,
                outputs_root=self.outputs_root,
                override_spec=parse_override_spec(str(params["override"])),
                authority_source_ids=authority,
            )
            path = write_comparison_report(
                session, experiment_id=result.experiment_id, outputs_root=self.outputs_root
            )
            return {**serialize(result), "comparison_path": str(path)}
        if op_id == "experiment.decide":
            experiment_row = decide_experiment(
                session,
                experiment_id=str(params["experiment"]),
                winner=str(params["winner"]),
                operator=str(params.get("operator") or actor),
                reason=params.get("reason"),
                ranking_path=self.config_dir / "ranking.yaml",
                write_back=bool(params.get("write_back", False)),
            )
            return {"experiment_id": experiment_row.id, "winner": experiment_row.winner}
        if op_id == "experiment.report":
            return {
                "path": str(
                    write_comparison_report(
                        session,
                        experiment_id=str(params["experiment"]),
                        outputs_root=self.outputs_root,
                    )
                )
            }
        if op_id == "wechat.preview":
            return serialize(
                push_edition_draft(
                    session,
                    edition_id=str(params["edition_id"]),
                    config=bundle.wechat,
                    config_root=self.config_dir,
                    outputs_root=self.outputs_root,
                    issue_no=params.get("issue_no"),
                    preview=True,
                )
            )
        if op_id in ("wechat.push", "wechat.review"):
            return serialize(
                push_edition_draft(
                    session,
                    edition_id=str(params["edition_id"]),
                    config=bundle.wechat,
                    config_root=self.config_dir,
                    outputs_root=self.outputs_root,
                    issue_no=params.get("issue_no"),
                    cover_image_url=params.get("cover_image_url"),
                    review_bundle=bundle,
                    review_only=op_id == "wechat.review",
                )
            )
        if op_id == "wechat.publish":
            return serialize(
                publish_edition_draft(
                    session,
                    edition_id=str(params["edition_id"]),
                    config=bundle.wechat,
                )
            )
        if op_id == "wechat.delete":
            delete_result = delete_edition_draft(
                session, media_id=str(params["media_id"]), config=bundle.wechat
            )
            return {"deleted": True, "media_id": str(params["media_id"]), "response": delete_result}
        raise ValueError(f"operation handler not implemented: {op_id}")

    def _rank(
        self,
        session: Session,
        club_id: str,
        date_value: str,
        bundle: ConfigBundle,
        authority: set[str],
    ) -> dict[str, int]:
        classify_stories(
            session, club_id=club_id, rules=bundle.classification, authority_source_ids=authority
        )
        build_editorial_contexts(
            session,
            club_id=club_id,
            business_date=date_value,
            rules=bundle.contexts,
            match_rules=bundle.match,
        )
        return {
            "ranked": rank_stories(
                session,
                club_id=club_id,
                business_date=date_value,
                ranking=bundle.ranking,
                editorial=bundle.editorial,
                authority_source_ids=authority,
            )
        }

    def _transfer(
        self, session: Session, club_id: str, date_value: str, bundle: ConfigBundle
    ) -> dict[str, Any]:
        claims = extract_transfer_claims(
            session, club_id=club_id, business_date=date_value, rules=bundle.transfers
        )
        case_ids = list(
            session.scalars(
                select(TransferCaseRecord.id).where(TransferCaseRecord.club_id == club_id)
            )
        )
        snapshots = [
            compute_probability(session, case_id=case_id, rules=bundle.transfers)
            for case_id in case_ids
        ]
        return {"claims": claims, "snapshots": serialize(snapshots)}

    def _append_event(
        self,
        session: Session,
        operation_id: str,
        event_type: str,
        *,
        stage_id: str | None = None,
        message: str | None = None,
        payload: dict[str, Any] | None = None,
    ) -> OperationEventRecord:
        sequence = (
            session.scalar(
                select(func.coalesce(func.max(OperationEventRecord.sequence), 0)).where(
                    OperationEventRecord.operation_request_id == operation_id
                )
            )
            or 0
        )
        event = OperationEventRecord(
            operation_request_id=operation_id,
            sequence=int(sequence) + 1,
            event_type=event_type,
            stage_id=stage_id,
            message=message,
            payload=payload or {},
        )
        session.add(event)
        session.flush()
        return event

    def _audit(
        self,
        session: Session,
        operation: OperationRequestRecord,
        *,
        result: str,
        after: dict[str, Any] | None = None,
    ) -> None:
        session.add(
            AuditEventRecord(
                actor=operation.actor,
                action=operation.operation_id,
                target_type="operation",
                target_id=operation.id,
                operation_request_id=operation.id,
                reason=operation.reason,
                after=after or {},
                config_hash=operation.config_hash,
                result=result,
            )
        )

    @staticmethod
    def _latest_per_key(
        session: Session, model: type[T], key_column: Any, time_column: Any, *filters: Any
    ) -> list[T]:
        rows = list(session.scalars(select(model).where(*filters).order_by(time_column.desc())))
        result: dict[Any, T] = {}
        for row in rows:
            result.setdefault(getattr(row, key_column.key), row)
        return list(result.values())

    @staticmethod
    def _map_latest(
        session: Session, model: type[T], key_column: Any, time_column: Any, ids: list[str]
    ) -> dict[str, T]:
        if not ids:
            return {}
        rows = list(
            session.scalars(select(model).where(key_column.in_(ids)).order_by(time_column.desc()))
        )
        result: dict[str, T] = {}
        for row in rows:
            result.setdefault(str(getattr(row, key_column.key)), row)
        return result

    @staticmethod
    def _parse_datetime(value: str) -> datetime:
        parsed = datetime.fromisoformat(value.replace(" ", "T"))
        return parsed if parsed.tzinfo else parsed.replace(tzinfo=UTC)

    @staticmethod
    def _parse_date(value: str) -> datetime:
        return datetime.fromisoformat(value).replace(tzinfo=UTC)
