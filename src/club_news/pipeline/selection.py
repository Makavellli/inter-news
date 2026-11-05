"""采集范围在编辑、日报与冻结快照间保持一致。"""

from collections.abc import Collection
from datetime import datetime

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from club_news.storage.models import (
    FactEvidenceRecord,
    FactRecord,
    NewsItemRecord,
    StoryMemberRecord,
)


def story_news_items(
    session: Session,
    story_id: str,
    *,
    since: datetime | None = None,
    news_item_ids: Collection[str] | None = None,
) -> list[NewsItemRecord]:
    """本次集合允许复用已入库文章, 但不能用列表刷新日期放行旧正文。"""
    query = (
        select(NewsItemRecord)
        .join(StoryMemberRecord, StoryMemberRecord.news_item_id == NewsItemRecord.id)
        .where(StoryMemberRecord.story_id == story_id)
    )
    if news_item_ids is not None:
        query = query.where(NewsItemRecord.id.in_(news_item_ids))
    elif since is not None:
        query = query.where(NewsItemRecord.collected_at >= since)
    if since is not None:
        query = query.where(
            func.coalesce(NewsItemRecord.published_at, NewsItemRecord.collected_at) >= since,
        )
    return list(session.scalars(query).unique())


def story_facts(
    session: Session, story_id: str, *, news_item_ids: Collection[str] | None = None
) -> list[FactRecord]:
    """限定输入时只携带有本次原文证据的 Fact。"""
    query = select(FactRecord).where(FactRecord.story_id == story_id)
    if news_item_ids is not None:
        query = query.where(
            FactRecord.id.in_(
                select(FactEvidenceRecord.fact_id).where(
                    FactEvidenceRecord.news_item_id.in_(news_item_ids)
                )
            )
        )
    return list(session.scalars(query))
