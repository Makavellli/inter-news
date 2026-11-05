"""Phase 11: 固定输入快照(InputSnapshot)与重放语义。

快照在 compose 时冻结所依赖的 Story/Decision/Fact 范围与内容,
后续历史重放只读快照, 不读取快照之后新增或修改的数据。
"""

from __future__ import annotations

import hashlib
import json
from collections.abc import Collection
from datetime import UTC, datetime

from sqlalchemy import select
from sqlalchemy.orm import Session

from club_news.pipeline.selection import story_facts, story_news_items
from club_news.storage.models import (
    InputSnapshotRecord,
    JobRun,
    NewsItemRecord,
    StoryDecisionRecord,
    StoryRecord,
)

SELECTED_LEVELS = ("main", "news", "brief")
DEFAULT_SNAPSHOT_TYPE = "story_set"


def snapshot_scope_key(club_id: str, business_date: str) -> str:
    """快照范围键: 同一俱乐部同一业务日期共用。"""
    return f"{club_id}:{business_date}"


def build_snapshot_payload(
    session: Session,
    *,
    club_id: str,
    business_date: str,
    as_of: datetime | None = None,
    since: datetime | None = None,
    source_run_id: str | None = None,
    authority_source_ids: set[str] | None = None,
    news_item_ids: Collection[str] | None = None,
    primary_subject_only: bool = False,
) -> dict[str, object]:
    """从当前数据库冻结一组可发布 Story 及其内容(受 as_of / since 约束)。

    since 为采集时间窗下限(对应 run --since-hours): 只纳入至少一条成员
    NewsItem 的 collected_at >= since 的 Story, 与日报时间窗保持一致。
    """
    authority = authority_source_ids or set()
    query = (
        select(StoryDecisionRecord)
        .where(
            StoryDecisionRecord.club_id == club_id,
            StoryDecisionRecord.publish_level.in_(SELECTED_LEVELS),
        )
        .order_by(StoryDecisionRecord.importance.desc())
    )
    if as_of is not None:
        query = query.where(StoryDecisionRecord.decided_at <= as_of)
    decisions = list(session.scalars(query))

    items: list[dict[str, object]] = []
    for decision in decisions:
        story = session.get(StoryRecord, decision.story_id)
        if story is None:
            continue
        if (
            primary_subject_only
            and story.data.get("club_relevance", {}).get("in_scope") is not True
        ):
            continue
        news_items = story_news_items(session, story.id, since=since, news_item_ids=news_item_ids)
        if not news_items:
            continue
        member_ids = [item.id for item in news_items]
        fact_ids = [
            fact.id
            for fact in story_facts(
                session,
                story.id,
                news_item_ids=member_ids if news_item_ids is not None or since else None,
            )
        ]
        items.append(
            {
                "story_id": story.id,
                "publish_level": decision.publish_level,
                "confidence": decision.confidence,
                "importance": decision.importance,
                "qualifier": decision.qualifier,
                "rules_version": decision.rules_version,
                "decided_at": decision.decided_at.isoformat(),
                "published_at": _latest_time(news_items),
                "title": story.title,
                "title_zh": story.title_zh,
                "body_zh": story.body_zh,
                "translation_status": story.edit_status,
                "source_credits": [
                    {
                        "url": item.url,
                        "platform": item.data.get("publisher_name", item.source_id),
                        "author": item.author,
                        "authors": item.data.get("authors", []),
                        "section": item.data.get("article_section", item.category),
                    }
                    for item in news_items
                ],
                "club_relevance": story.data.get("club_relevance"),
                "body_media": [
                    {**image, "source_url": item.url}
                    for item in news_items
                    for image in item.data.get("body_media", [])
                    if isinstance(image, dict)
                ],
                "latest_body": _latest_body(news_items),
                "member_ids": member_ids,
                "fact_ids": fact_ids,
                "source_refs": [
                    {"source_name": item.source_id, "url": item.url} for item in news_items
                ],
                "official": any(item.source_id in authority for item in news_items),
            }
        )
    return {
        "snapshot_type": DEFAULT_SNAPSHOT_TYPE,
        "club_id": club_id,
        "business_date": business_date,
        "as_of": as_of.isoformat() if as_of is not None else None,
        "source_run_id": source_run_id,
        "since": since.isoformat() if since is not None else None,
        "news_item_ids": sorted(news_item_ids) if news_item_ids is not None else None,
        "primary_subject_only": primary_subject_only,
        "items": items,
    }


def _latest_time(items: list[NewsItemRecord]) -> str | None:
    times = [item.published_at for item in items if item.published_at is not None]
    return max(times).isoformat() if times else None


def _latest_body(items: list[NewsItemRecord]) -> str | None:
    """取最新一条有正文的原文作为未翻译时的降级正文。"""
    ordered = sorted(
        items,
        key=lambda item: (item.published_at is not None, item.published_at or item.collected_at),
        reverse=True,
    )
    for item in ordered:
        if item.content:
            return item.content
    for item in ordered:
        if item.summary:
            return item.summary
    return None


def snapshot_content_hash(payload: dict[str, object]) -> str:
    """快照内容 hash: 相同冻结输入得到相同 ID, 支持幂等复用。

    来源运行 ID 只是元数据, 不参与内容 hash, 避免同内容因运行不同而重复建快照。
    """
    content = {key: value for key, value in payload.items() if key != "source_run_id"}
    raw = json.dumps(content, ensure_ascii=False, sort_keys=True)
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()


def resolve_input_snapshot(
    session: Session,
    *,
    club_id: str,
    business_date: str,
    input_snapshot_id: str = "latest",
    as_of: datetime | None = None,
    since: datetime | None = None,
    input_run_id: str | None = None,
    source_run_id: str | None = None,
    authority_source_ids: set[str] | None = None,
    news_item_ids: Collection[str] | None = None,
    primary_subject_only: bool = False,
) -> InputSnapshotRecord:
    """解析 compose 输入: 显式快照 > 指定运行的最后快照 > 最新冻结。

    显式快照与历史运行快照只读复用; 未指定时按当前库状态生成新快照,
    相同内容 hash 直接复用, 避免无意义增长。
    """
    scope_key = snapshot_scope_key(club_id, business_date)
    if input_snapshot_id != "latest":
        snapshot = session.get(InputSnapshotRecord, input_snapshot_id)
        if snapshot is None:
            raise ValueError(f"input snapshot not found: {input_snapshot_id}")
        if snapshot.club_id != club_id or snapshot.business_date != business_date:
            raise ValueError("input snapshot scope does not match club/business_date")
        return snapshot
    if input_run_id:
        run = session.get(JobRun, input_run_id)
        bound_id = run.data.get("input_snapshot_id") if run is not None else None
        if bound_id:
            return resolve_input_snapshot(
                session,
                club_id=club_id,
                business_date=business_date,
                input_snapshot_id=str(bound_id),
            )
        snapshot = session.scalar(
            select(InputSnapshotRecord)
            .where(InputSnapshotRecord.source_run_id == input_run_id)
            .order_by(InputSnapshotRecord.created_at.desc())
        )
        if snapshot is None:
            raise ValueError(f"no input snapshot for run: {input_run_id}")
        if snapshot.club_id != club_id or snapshot.business_date != business_date:
            raise ValueError("input run snapshot scope does not match club/business_date")
        return snapshot

    payload = build_snapshot_payload(
        session,
        club_id=club_id,
        business_date=business_date,
        as_of=as_of,
        since=since,
        source_run_id=source_run_id,
        authority_source_ids=authority_source_ids,
        news_item_ids=news_item_ids,
        primary_subject_only=primary_subject_only,
    )
    content_hash = snapshot_content_hash(payload)
    existing = session.scalar(
        select(InputSnapshotRecord).where(
            InputSnapshotRecord.scope_key == scope_key,
            InputSnapshotRecord.content_hash == content_hash,
        )
    )
    if existing is not None:
        return existing
    snapshot = InputSnapshotRecord(
        club_id=club_id,
        business_date=business_date,
        snapshot_type=DEFAULT_SNAPSHOT_TYPE,
        scope_key=scope_key,
        as_of=as_of if as_of is not None else datetime.now(UTC),
        source_run_id=source_run_id,
        content_hash=content_hash,
        payload=payload,
    )
    session.add(snapshot)
    session.flush()
    return snapshot
