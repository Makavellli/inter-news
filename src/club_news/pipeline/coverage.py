"""在不可变快照上进行事件级选稿, 不改写原始Story和历史Edition。"""

from collections import Counter
from collections.abc import Callable
from datetime import date, datetime, timedelta
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, ValidationError
from sqlalchemy import select, true
from sqlalchemy.orm import Session

from club_news.ai.coverage import generate_coverage_plan
from club_news.ai.factory import build_polish_provider
from club_news.ai.polish import (
    PolishProvider,
    resolve_polish_system_prompt,
    validate_club_relevance,
)
from club_news.config.loader import AI_MODEL_FIELDS
from club_news.config.models import ConfigBundle
from club_news.pipeline.editorial_checks import remove_duplicate_paragraphs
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
        counts = Counter(ids)
        raise ValueError(
            "事件选稿必须完整覆盖本期ID且不得重复或虚构ID"
            f"; missing={sorted(current_ids - set(ids))}"
            f"; duplicate={sorted(key for key, count in counts.items() if count > 1)}"
            f"; unknown={sorted(set(ids) - current_ids)}"
        )
    groups: list[CoverageGroup] = []
    for group in plan.groups:
        if not set(group.previous_refs) <= history_refs:
            raise ValueError("事件选稿引用了未提供的历史稿")
        if group.kind == "repeat" and (len(group.story_ids) != 1 or not group.previous_refs):
            raise ValueError("跨期排除必须逐篇单列并引用实际已推草稿")
        if group.kind in {"commentary", "update", "other"} and len(group.story_ids) > 1:
            groups.extend(
                group.model_copy(
                    update={
                        "story_ids": [story_id],
                        "reason": "独立稿件按规则逐篇保留; 模型分组依据: " + group.reason,
                    }
                )
                for story_id in group.story_ids
            )
        else:
            groups.append(group)
    return CoveragePlan(groups=groups)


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
    if bundle.ai.for_translation().provider != "mock" and any(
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
    # 选稿只比较编辑稿与历史刊物。完整原文、图片和证据仍留在快照中供合写与审计。
    planning_fields = (
        "story_id",
        "title",
        "title_zh",
        "body_zh",
        "published_at",
        "source_refs",
        "source_credits",
    )
    request = {
        "current": [{key: entry.get(key) for key in planning_fields} for entry in entries],
        "history": history,
    }
    protected = {
        review.story_id
        for review in _active_reviews(session, snapshot.club_id, snapshot.business_date)
        if review.action in {"pin", "boost"}
    }
    input_hash = snapshot_content_hash(
        {
            "parent_hash": snapshot.content_hash,
            "issue_checks": 1,
            "polish_prompt": resolve_polish_system_prompt(bundle.prompts),
            "eligible_ids": sorted(entry["story_id"] for entry in entries),
            "protected_ids": sorted(protected),
            "history": history,
            "prompt": prompt.model_dump(mode="json"),
            "policy": policy.model_dump(),
            "ai": bundle.ai.model_dump(mode="json", exclude=AI_MODEL_FIELDS),
            **(
                {
                    "translation": bundle.ai.connections[
                        bundle.ai.translation_connection
                    ].model_dump(mode="json")
                }
                if bundle.ai.translation_connection
                else {}
            ),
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
    current_ids = {entry["story_id"] for entry in entries}
    history_refs = {entry["ref"] for entry in history}
    if not entries:
        plan = CoveragePlan(groups=[])
    elif planner is not None:
        plan = validate_plan(planner(request), current_ids, history_refs)
    else:
        value = generate_coverage_plan(bundle.ai, prompt.system_prompt, request)
        try:
            plan = validate_plan(value, current_ids, history_refs)
        except ValueError as error:
            feedback = (
                "输出字段不符合 JSON 结构" if isinstance(error, ValidationError) else str(error)
            )
            retry_prompt = (
                f"{prompt.system_prompt}\n\n上次校验失败: {feedback}。"
                "请重新给出完整计划, 逐组检查 story_ids 数量及全部 ID 的唯一归属。"
                f"本期合法 ID 共 {len(current_ids)} 个: {sorted(current_ids)}。"
                "逐字复制这些 ID。只修正集合归属错误, 不得遗漏任何候选稿。"
            )
            value = generate_coverage_plan(
                bundle.ai, retry_prompt, {**request, "previous_invalid_plan": value}
            )
            plan = validate_plan(value, current_ids, history_refs)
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
                bundle.ai.for_translation(),
                system_prompt=resolve_polish_system_prompt(bundle.prompts),
            )
            kind = (
                "赛后综述: 结果与关键过程。人物专访单列时, 省去其成长经历和采访原话"
                if group.kind == "summary"
                else "同一人物同一次采访的合并稿"
            )
            task_data: dict[str, Any] = {
                "editorial_task": f"生成{kind}。合并重复内容并保留独特信息与说话人, 不得新增事实。"
            }
            if bundle.editorial.primary_subject_only:
                club = next(club for club in bundle.clubs if club.id == snapshot.club_id)
                task_data["club_scope_policy"] = {
                    "primary_subject_only": True,
                    "club_id": club.id,
                    "club_names": [club.name.zh, club.name.en, club.name.official, *club.aliases],
                }
            task = StoryRecord(
                id=leader["story_id"],
                club_id=snapshot.club_id,
                title=kind,
                data=task_data,
            )
            edited = provider.polish_story(
                task, raw, facts, target_language=bundle.ai.target_language
            )
            edited = validate_club_relevance(edited, task, raw)
            if bundle.editorial.primary_subject_only:
                assert edited.club_relevance is not None
                if not edited.club_relevance.in_scope:
                    raise ValueError("归并稿未通过俱乐部主体范围审核, 拒绝冻结")
                result["club_relevance"] = edited.club_relevance.model_dump(mode="json")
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
    actions = remove_duplicate_paragraphs(selected)
    payload = {
        **snapshot.payload,
        "items": selected,
        "coverage": {
            "editorial_actions": actions,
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
