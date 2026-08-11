"""中文编辑/润色环节: 从选定 Story 生成中文标题与正文, 受事实账本约束。"""

from __future__ import annotations

from sqlalchemy import select
from sqlalchemy.orm import Session

from club_news.ai.polish import PolishProvider
from club_news.storage.models import (
    FactRecord,
    NewsItemRecord,
    StoryDecisionRecord,
    StoryMemberRecord,
    StoryRecord,
    utcnow,
)

SELECTED_LEVELS = ("main", "news", "brief")


def edit_stories(
    session: Session,
    *,
    club_id: str,
    provider: PolishProvider,
    target_language: str = "zh-CN",
) -> int:
    """为已选中(可发布)的 Story 填充中文标题/正文与编辑状态。"""
    story_ids = [
        row.story_id
        for row in session.scalars(
            select(StoryDecisionRecord).where(
                StoryDecisionRecord.club_id == club_id,
                StoryDecisionRecord.publish_level.in_(SELECTED_LEVELS),
            )
        )
    ]
    edited = 0
    for story_id in story_ids:
        story = session.get(StoryRecord, story_id)
        if story is None:
            continue
        member_ids = [
            row.news_item_id
            for row in session.scalars(
                select(StoryMemberRecord).where(StoryMemberRecord.story_id == story_id)
            )
        ]
        items = (
            list(session.scalars(select(NewsItemRecord).where(NewsItemRecord.id.in_(member_ids))))
            if member_ids
            else []
        )
        facts = list(session.scalars(select(FactRecord).where(FactRecord.story_id == story_id)))
        result = provider.polish_story(story, items, facts, target_language=target_language)
        story.title_zh = result.title_zh
        story.body_zh = result.body_zh
        story.edit_status = "translated" if result.title_zh != story.title else "raw"
        story.edited_at = utcnow()
        edited += 1
    session.flush()
    return edited
