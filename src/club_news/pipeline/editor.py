"""中文编辑/润色环节: 从选定 Story 生成中文标题与正文, 受事实账本约束。"""

from __future__ import annotations

import logging
from collections.abc import Collection
from dataclasses import dataclass, field
from datetime import datetime

from sqlalchemy import select
from sqlalchemy.orm import Session

from club_news.ai.polish import PolishProvider, validate_club_relevance
from club_news.config.models import ClubConfig
from club_news.pipeline.selection import story_facts, story_news_items
from club_news.storage.models import (
    StoryDecisionRecord,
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
    since: datetime | None = None,
    news_item_ids: Collection[str] | None = None,
    club: ClubConfig | None = None,
    primary_subject_only: bool = False,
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
        items = story_news_items(session, story_id, since=since, news_item_ids=news_item_ids)
        if not items:
            continue
        if primary_subject_only:
            if club is None or club.id != club_id:
                raise ValueError("主体审核需要与运行一致的俱乐部配置")
            scope_data = dict(story.data)
            scope_data.pop("club_relevance", None)
            story.data = {
                **scope_data,
                "club_scope_policy": {
                    "primary_subject_only": True,
                    "club_id": club.id,
                    "club_names": [club.name.zh, club.name.en, club.name.official, *club.aliases],
                },
            }
        facts = story_facts(
            session,
            story_id,
            news_item_ids=[item.id for item in items]
            if news_item_ids is not None or since
            else None,
        )
        try:
            result = provider.polish_story(story, items, facts, target_language=target_language)
            result = validate_club_relevance(result, story, items)
            if primary_subject_only:
                relevance = result.club_relevance
                assert relevance is not None
                story.data = {**story.data, "club_relevance": relevance.model_dump(mode="json")}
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
    if failures and edited == 0:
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
