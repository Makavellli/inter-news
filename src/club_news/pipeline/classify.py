"""Phase 13: 确定性 Story 分类(类别/球队范围/主题), 规则版本内幂等。"""

from __future__ import annotations

import re
from collections.abc import Sequence
from urllib.parse import urlsplit

from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from club_news.config.models import CategoryRule, ClassificationConfig
from club_news.storage.models import (
    NewsItemRecord,
    StoryClassificationRecord,
    StoryMemberRecord,
    StoryRecord,
)


def classify_stories(
    session: Session,
    *,
    club_id: str,
    rules: ClassificationConfig,
    authority_source_ids: set[str] | None = None,
) -> int:
    """重建俱乐部所有 Story 的分类(同规则版本内幂等替换)。"""
    session.execute(
        delete(StoryClassificationRecord).where(
            StoryClassificationRecord.club_id == club_id,
            StoryClassificationRecord.rules_version == rules.rules_version,
        )
    )
    authority = authority_source_ids or set()
    stories = list(session.scalars(select(StoryRecord).where(StoryRecord.club_id == club_id)))
    for story in stories:
        items = _story_items(session, story.id)
        title_text = _title_text(story, items)
        content_text = _story_text(story, items)
        official = any(item.source_id in authority for item in items)
        category, category_topics = _classify(
            title_text,
            content_text,
            official,
            rules.categories,
            renewal_keywords=rules.renewal_keywords,
        )
        team_scope, scope_topics = _team_scope(title_text, rules)
        topics = sorted({*category_topics, *scope_topics})
        session.add(
            StoryClassificationRecord(
                story_id=story.id,
                club_id=club_id,
                category=category,
                team_scope=team_scope,
                competition=None,
                people=[],
                topics=topics,
                method="rule",
                rules_version=rules.rules_version,
                confidence=1.0,
                evidence={"official": official, "matched_keywords": topics},
            )
        )
    session.flush()
    return len(stories)


def _story_items(session: Session, story_id: str) -> list[NewsItemRecord]:
    member_ids = [
        row.news_item_id
        for row in session.scalars(
            select(StoryMemberRecord).where(StoryMemberRecord.story_id == story_id)
        )
    ]
    if not member_ids:
        return []
    return list(session.scalars(select(NewsItemRecord).where(NewsItemRecord.id.in_(member_ids))))


def _title_text(story: StoryRecord, items: Sequence[NewsItemRecord]) -> str:
    """标题级文本: 标题 + 各来源标题与摘要(摘要通常为导语, 信号强)。"""
    parts = [story.title, story.title_zh or ""]
    for item in items:
        # 文章路径保留 podcast/fixtures 等体裁信号, 不让历史节目中的 return 变成伤愈。
        path = urlsplit(item.canonical_url).path.replace("-", " ").replace("_", " ")
        parts.extend([item.title, item.summary or "", path])
    return " ".join(parts).lower()


def _story_text(story: StoryRecord, items: Sequence[NewsItemRecord]) -> str:
    """全文文本: 标题 + 来源标题/正文/摘要。"""
    parts = [story.title, story.title_zh or ""]
    for item in items:
        parts.extend([item.title, item.content or "", item.summary or ""])
    return " ".join(parts).lower()


def _keyword_hit(text: str, keyword: str) -> bool:
    """词首边界匹配, 避免 "out" 误中 "about" 等子串。"""
    return re.search(r"\b" + re.escape(keyword.lower()), text) is not None


# 正文级强信号类别: 这些关键词出现在正文中才可靠, 比赛/生活等弱词只在标题级使用
_CONTENT_CATEGORIES = {
    "transfer",
    "availability",
    "national",
    "academy",
    "business",
    "fact_check",
    "press",
    "history",
}


def _classify(
    title_text: str,
    content_text: str,
    official: bool,
    categories: Sequence[CategoryRule],
    *,
    renewal_keywords: Sequence[str] = (),
) -> tuple[str, list[str]]:
    """标题关键词优先; 正文只用于强信号类别; official 作为权威源兜底。

    优先级:
    1. 官方来源 + 标题命中续约词 -> official(官宣速递), 避免续约被误判为转会;
    2. 标题关键词(跳过 official, 由兜底处理);
    3. 正文只对强信号类别匹配 content_keywords(缺省沿用 keywords);
    4. 官方来源兜底 -> official; 其余 -> general。
    """
    if official:
        renewal_hits = [
            keyword for keyword in renewal_keywords if _keyword_hit(title_text, keyword)
        ]
        if renewal_hits:
            return "official", renewal_hits
    # 标题 "发言者: “引语”" 模式 -> 发布会/采访(覆盖赛后采访、发布会与名宿/媒体言论)
    if re.search(r":\s*[“”\x22']|\uff1a\s*[“”\x22']", title_text):
        return "press", ["quoted_statement"]
    for category in categories:
        if category.id == "official":
            continue
        hits = [keyword for keyword in category.keywords if _keyword_hit(title_text, keyword)]
        if hits:
            return category.id, hits
    for category in categories:
        if category.id not in _CONTENT_CATEGORIES:
            continue
        content_words = category.content_keywords or category.keywords
        hits = [keyword for keyword in content_words if _keyword_hit(content_text, keyword)]
        if hits:
            return category.id, hits
    if official:
        return "official", []
    return "general", []


def _team_scope(text: str, rules: ClassificationConfig) -> tuple[str, list[str]]:
    for scope in rules.team_scopes:
        hits = [keyword for keyword in scope.keywords if _keyword_hit(text, keyword)]
        if hits:
            return scope.id, hits
    return rules.default_team_scope, []


def _normalize_keyword(keyword: str) -> str:
    return re.sub(r"\s+", " ", keyword.strip().lower())
