"""中文编辑/润色环节: 从选定 Story 生成中文标题与正文, 受事实账本约束。"""

from __future__ import annotations

import logging
from dataclasses import dataclass, field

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
logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class EditSummary:
    """编辑结果: 成功数、失败数与失败详情(单篇可归因)。"""

    edited: int
    failed: int = 0
    failure_details: list[str] = field(default_factory=list)


def edit_stories(
    session: Session,
    *,
    club_id: str,
    provider: PolishProvider,
    target_language: str = "zh-CN",
) -> EditSummary:
    """为已选中(可发布)的 Story 填充中文标题/正文与编辑状态。

    单篇失败不中断整体: 记录失败并标记 edit_status=error;
    全部失败时抛出聚合错误, 便于运行方快速定位。
    """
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
    failures: list[tuple[str, str, str]] = []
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
        try:
            result = provider.polish_story(story, items, facts, target_language=target_language)
        except Exception as exc:
            failures.append((story_id, story.title, str(exc)))
            story.edit_status = "error"
            story.edited_at = utcnow()
            logger.warning("编辑失败 story=%s title=%r error=%s", story_id, story.title, exc)
            continue
        story.title_zh = result.title_zh
        story.body_zh = result.body_zh
        story.edit_status = "translated" if result.title_zh != story.title else "raw"
        story.edited_at = utcnow()
        edited += 1
    session.flush()
    if failures and len(failures) == len(story_ids):
        detail = "; ".join(
            f"{story_id}:{title[:30]} ({err[:80]})" for story_id, title, err in failures[:8]
        )
        raise RuntimeError(f"edit 全部失败({len(failures)}/{len(story_ids)}): {detail}")
    for story_id, title, err in failures:
        logger.info("编辑失败(已跳过) story=%s title=%r error=%s", story_id, title, err)
    return EditSummary(
        edited=edited,
        failed=len(failures),
        failure_details=[f"{story_id} ({title[:40]}): {err}" for story_id, title, err in failures],
    )
