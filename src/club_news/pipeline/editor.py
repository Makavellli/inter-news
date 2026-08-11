"""中文编辑/润色环节: 从选定 Story 生成中文标题与正文, 受事实账本约束。"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Protocol

from sqlalchemy import select
from sqlalchemy.orm import Session

from club_news.storage.models import (
    FactRecord,
    NewsItemRecord,
    StoryDecisionRecord,
    StoryMemberRecord,
    StoryRecord,
    utcnow,
)

SELECTED_LEVELS = ("main", "news", "brief")


@dataclass(frozen=True)
class PolishResult:
    title_zh: str
    body_zh: str
    notes: list[str] = field(default_factory=list)


class PolishProvider(Protocol):
    """把 Story 加工为中文标题/正文; 实现者不得凭空补充事实。"""

    def polish_story(
        self,
        story: StoryRecord,
        items: list[NewsItemRecord],
        facts: list[FactRecord],
        *,
        target_language: str,
    ) -> PolishResult: ...


class MockPolishProvider:
    """离线占位 Provider: 不翻译, 仅返回原文并标记待接入真实翻译。"""

    def polish_story(
        self,
        story: StoryRecord,
        items: list[NewsItemRecord],
        facts: list[FactRecord],
        *,
        target_language: str,
    ) -> PolishResult:
        body = _latest_body(items)
        return PolishResult(
            title_zh=story.title,
            body_zh=body or story.title,
            notes=["原始语言未翻译: 请启用 CodexProvider/OpenAI API 进行中文润色"],
        )


class CodexPolishProvider:
    """Codex CLI 适配器占位: 真实翻译需在配置 API/CLI 后启用。"""

    def __init__(self, command: str = "codex", model: str | None = None) -> None:
        self._command = command
        self._model = model

    def polish_story(
        self,
        story: StoryRecord,
        items: list[NewsItemRecord],
        facts: list[FactRecord],
        *,
        target_language: str,
    ) -> PolishResult:
        raise RuntimeError("CodexPolishProvider 尚未启用: 请在编辑阶段配置真实 Provider")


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


def _latest_body(items: list[NewsItemRecord]) -> str | None:
    """取最新成员正文(按发布时间), 无正文则回退摘要。"""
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
