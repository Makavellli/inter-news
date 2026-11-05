"""在不可变快照上进行事件级选稿, 不改写原始Story和历史Edition。"""

from collections.abc import Callable
from datetime import date, datetime, timedelta
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import select, true
from sqlalchemy.orm import Session

from club_news.ai.coverage import generate_coverage_plan
from club_news.ai.factory import build_polish_provider
from club_news.ai.polish import PolishProvider, resolve_polish_system_prompt
from club_news.config.models import ConfigBundle
from club_news.pipeline.rank import _active_reviews, latest_rank_rules
from club_news.pipeline.snapshot import resolve_input_snapshot, snapshot_content_hash
from club_news.storage.models import (
    EditionItemRecord,
    EditionModuleRecord,
    EditionRunRecord,
    FactRecord,
    InputSnapshotRecord,
    NewsItemRecord,
    PublicationRecord,
    RankDecisionRecord,
    StoryRecord,
)


class CoverageGroup(BaseModel):
    model_config = ConfigDict(extra="forbid")
    story_ids: list[str] = Field(min_length=1)
    kind: Literal["summary", "interview", "commentary", "update", "other", "repeat"]
    reason: str = Field(min_length=1)
    previous_refs: list[str] = Field(default_factory=list)


class CoveragePlan(BaseModel):
    model_config = ConfigDict(extra="forbid")
    groups: list[CoverageGroup]


def prepare_snapshot(
    session: Session, bundle: ConfigBundle, **selection: Any
) -> InputSnapshotRecord:
    """采编入口先完成语义选稿, compose/render仍只消费冻结结果。"""
    snapshot = resolve_input_snapshot(
        session,
        authority_source_ids={s.id for s in bundle.sources if "authority" in s.roles},
        primary_subject_only=bundle.editorial.primary_subject_only,
        **selection,
    )
    # 显式历史重放保持原快照的语义, 不补做今天的选择。
    if selection.get("input_snapshot_id", "latest") != "latest" or selection.get("input_run_id"):
        return snapshot
    return curate_snapshot(session, snapshot, bundle)


def validate_plan(
    value: dict[str, Any], current_ids: set[str], history_refs: set[str]
) -> CoveragePlan:
    """语义由模型判断, 集合完整、单次归属和历史依据由代码强制保证。"""
    plan = CoveragePlan.model_validate(value)
    ids = [story_id for group in plan.groups for story_id in group.story_ids]
    if set(ids) != current_ids or len(ids) != len(set(ids)):
        raise ValueError("事件选稿必须完整覆盖本期ID且不得重复或虚构ID")
    for group in plan.groups:
        if not set(group.previous_refs) <= history_refs:
            raise ValueError("事件选稿引用了未提供的历史稿")
        if group.kind == "repeat" and not group.previous_refs:
            raise ValueError("跨期排除必须引用实际已推草稿")
        if group.kind in {"commentary", "update", "other", "repeat"} and len(group.story_ids) != 1:
            raise ValueError("独立评论、新进展和其他新闻不能强行归并")
    return plan


def apply_summary_guard(plan: CoveragePlan) -> CoveragePlan:
    """已有同事件综述时, 不因改写为五佳时刻等新文章而再发完整赛果。"""
    groups: list[CoverageGroup] = []
    for group in plan.groups:
        if group.kind == "summary" and group.previous_refs:
            groups.extend(
                CoverageGroup(
                    story_ids=[story_id],
                    kind="repeat",
                    reason="该事件已有综述, 本期不重发整场回顾; " + group.reason,
                    previous_refs=group.previous_refs,
                )
                for story_id in group.story_ids
            )
        else:
            groups.append(group)
    return CoveragePlan(groups=groups)


def previous_coverage(
    session: Session,
    *,
    club_id: str,
    business_date: str,
    profile_id: str,
    history_days: int,
    as_of: datetime | None = None,
) -> list[dict[str, Any]]:
    """只对照此前已推的同Profile稿件, 每日采用最新成功版本, 排除未来与失败稿。"""
    since = (date.fromisoformat(business_date) - timedelta(days=history_days)).isoformat()
    editions = list(
        session.scalars(
            select(EditionRunRecord)
            .join(PublicationRecord, PublicationRecord.edition_id == EditionRunRecord.id)
            .where(
                EditionRunRecord.club_id == club_id,
                EditionRunRecord.profile_id == profile_id,
                EditionRunRecord.business_date >= since,
                EditionRunRecord.business_date < business_date,
                PublicationRecord.status.in_(("pushed", "published", "publishing")),
                PublicationRecord.channel_id == "wechat",
                PublicationRecord.created_at <= as_of if as_of is not None else true(),
            )
            .order_by(PublicationRecord.created_at.desc())
        ).unique()
    )
    seen: set[str] = set()
    history: list[dict[str, Any]] = []
    for edition in editions:
        if edition.business_date in seen:
            continue
        seen.add(edition.business_date)
        for item in session.scalars(
            select(EditionItemRecord)
            .join(EditionModuleRecord)
            .where(EditionModuleRecord.edition_id == edition.id)
        ):
            history.append(
                {
                    "ref": f"{edition.id}:{item.story_id}",
                    "business_date": edition.business_date,
                    "title": item.title,
                    "body": item.body,
                    "sources": item.source_refs,
                }
            )
    return history


def curate_snapshot(
    session: Session,
    snapshot: InputSnapshotRecord,
    bundle: ConfigBundle,
    *,
    planner: Callable[[dict[str, Any]], dict[str, Any]] | None = None,
    polisher: PolishProvider | None = None,
) -> InputSnapshotRecord:
    """生成新选稿快照, 原快照/原文/中文稿/历史草稿均保留。"""
    policy = bundle.editorial.coverage
    if not policy.enabled or snapshot.payload.get("coverage"):
        return snapshot
    prompt = bundle.prompts.get(policy.prompt_id)
    if prompt is None or not prompt.system_prompt:
        raise ValueError(f"事件选稿Prompt未配置: {policy.prompt_id}")
    candidates = snapshot.payload.get("items", [])
    entries = candidates
    rank_rules = latest_rank_rules(
        session, club_id=snapshot.club_id, business_date=snapshot.business_date
    )
    if rank_rules is not None:
        allowed = set(
            session.scalars(
                select(RankDecisionRecord.story_id).where(
                    RankDecisionRecord.club_id == snapshot.club_id,
                    RankDecisionRecord.business_date == snapshot.business_date,
                    RankDecisionRecord.rules_version == rank_rules,
                    RankDecisionRecord.tier != "HOLD",
                )
            )
        )
        entries = [e for e in entries if e["story_id"] in allowed]
    if bundle.ai.provider != "mock" and any(
        not entry.get("title_zh")
        or not entry.get("body_zh")
        or entry.get("translation_status", "translated") != "translated"
        for entry in entries
    ):
        raise ValueError("事件选稿输入存在未完成中文编辑的候选稿, 禁止用归并绕过编辑闸门")
    history = previous_coverage(
        session,
        club_id=snapshot.club_id,
        business_date=snapshot.business_date,
        profile_id=bundle.editorial.default_profile,
        history_days=policy.history_days,
        as_of=snapshot.as_of,
    )
    request = {"current": entries, "history": history}
    protected = {
        review.story_id
        for review in _active_reviews(session, snapshot.club_id, snapshot.business_date)
        if review.action in {"pin", "boost"}
    }
    input_hash = snapshot_content_hash(
        {
            "parent_hash": snapshot.content_hash,
            "eligible_ids": sorted(entry["story_id"] for entry in entries),
            "protected_ids": sorted(protected),
            "history": history,
            "prompt": prompt.model_dump(mode="json"),
            "policy": policy.model_dump(),
            "ai": bundle.ai.model_dump(mode="json"),
        }
    )
    cached = session.scalar(
        select(InputSnapshotRecord).where(
            InputSnapshotRecord.scope_key == snapshot.scope_key,
            InputSnapshotRecord.payload["coverage"]["input_hash"].as_string() == input_hash,
        )
    )
    if cached is not None:
        return cached
    value = (
        (
            planner(request)
            if planner
            else generate_coverage_plan(bundle.ai, prompt.system_prompt, request)
        )
        if entries
        else {"groups": []}
    )
    plan = validate_plan(value, {item["story_id"] for item in entries}, {h["ref"] for h in history})
    plan = apply_summary_guard(plan)
    by_id = {entry["story_id"]: entry for entry in entries}
    history_urls = {ref["url"] for item in history for ref in item["sources"]}
    for group in plan.groups:
        if group.kind != "repeat":
            continue
        entry = by_id[group.story_ids[0]]
        if entry["story_id"] in protected:
            group.kind = "other"
            group.reason = "人工提升或置顶, 保留该稿; " + group.reason
            continue
        text = f"{entry.get('title', '')} {entry.get('title_zh', '')}".casefold()
        if any(word.casefold() in text for word in policy.new_development_keywords) and any(
            ref["url"] not in history_urls for ref in entry["source_refs"]
        ):
            group.kind = "update"
            group.reason = "新URL命中新增进展保护词, 保守保留; " + group.reason
    selected: list[dict[str, Any]] = []
    dispositions: dict[str, dict[str, Any]] = {
        e["story_id"]: {"reason": "not_ranked_or_hidden"} for e in candidates if e not in entries
    }
    edit_notes: dict[str, list[str]] = {}
    for group in plan.groups:
        members = [by_id[story_id] for story_id in group.story_ids]
        # 保守继承最可信成员的排序身份, 不把来源数量当独立证实。
        leader = max(
            members,
            key=lambda entry: (
                entry["story_id"] in protected,
                entry["confidence"],
                entry["importance"],
            ),
        )
        for member in members:
            dispositions[member["story_id"]] = {
                "reason": "previously_covered"
                if group.kind == "repeat"
                else "selected"
                if member is leader
                else "merged_into_event",
                "representative_story_id": None if group.kind == "repeat" else leader["story_id"],
                "kind": group.kind,
                "note": group.reason,
                "previous_refs": group.previous_refs,
            }
        if group.kind == "repeat":
            continue
        result = dict(leader)
        result["coverage_kind"] = group.kind
        if len(members) > 1:
            member_ids = sorted({mid for member in members for mid in member["member_ids"]})
            fact_ids = sorted({fid for member in members for fid in member["fact_ids"]})
            raw = list(
                session.scalars(select(NewsItemRecord).where(NewsItemRecord.id.in_(member_ids)))
            )
            facts = list(session.scalars(select(FactRecord).where(FactRecord.id.in_(fact_ids))))
            if len(raw) != len(member_ids):
                raise ValueError("归并稿缺少冻结原文, 拒绝猜测补写")
            provider = polisher or build_polish_provider(
                bundle.ai, system_prompt=resolve_polish_system_prompt(bundle.prompts)
            )
            kind = (
                "赛后综述: 结果、关键过程与主要回应"
                if group.kind == "summary"
                else "同一人物同一次采访的合并稿"
            )
            task = StoryRecord(
                id=leader["story_id"],
                club_id=snapshot.club_id,
                title=kind,
                data={
                    "editorial_task": f"生成{kind}。"
                    "合并重复内容并保留独特信息与说话人, 不得新增事实。"
                },
            )
            edited = provider.polish_story(
                task, raw, facts, target_language=bundle.ai.target_language
            )
            if not edited.title_zh.strip() or not edited.body_zh.strip():
                raise ValueError("归并正文为空, 拒绝冻结")
            edit_notes[leader["story_id"]] = edited.notes
            result.update(
                title_zh=edited.title_zh,
                body_zh=edited.body_zh,
                member_ids=member_ids,
                fact_ids=fact_ids,
                source_credits=[
                    credit for member in members for credit in member.get("source_credits", [])
                ],
                source_refs=list(
                    {
                        (ref["source_name"], ref["url"]): ref
                        for member in members
                        for ref in member["source_refs"]
                    }.values()
                ),
                body_media=[image for member in members for image in member.get("body_media", [])],
                confidence=min(member["confidence"] for member in members),
                official=all(member["official"] for member in members),
                qualifier=any(member["qualifier"] for member in members),
            )
        selected.append(result)
    payload = {
        **snapshot.payload,
        "items": selected,
        "coverage": {
            "input_hash": input_hash,
            "prompt_id": policy.prompt_id,
            "prompt_version": prompt.version,
            "plan": plan.model_dump(),
            "history": history,
            "candidates": candidates,
            "edit_notes": edit_notes,
            "dispositions": dispositions,
            "parent_snapshot_id": snapshot.id,
        },
    }
    content_hash = snapshot_content_hash(payload)
    existing = session.scalar(
        select(InputSnapshotRecord).where(
            InputSnapshotRecord.scope_key == snapshot.scope_key,
            InputSnapshotRecord.content_hash == content_hash,
        )
    )
    if existing:
        return existing
    curated = InputSnapshotRecord(
        club_id=snapshot.club_id,
        business_date=snapshot.business_date,
        snapshot_type=snapshot.snapshot_type,
        scope_key=snapshot.scope_key,
        as_of=snapshot.as_of,
        source_run_id=snapshot.source_run_id,
        content_hash=content_hash,
        payload=payload,
    )
    session.add(curated)
    session.flush()
    return curated
