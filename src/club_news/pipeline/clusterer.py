# 中文业务说明: Story 聚类与生命周期, 重复(文章)与事件(Story)分离。

"""Story clustering and lifecycle management."""

from __future__ import annotations

import re
from collections.abc import Sequence
from datetime import timedelta

from rapidfuzz import fuzz
from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from club_news.config.models import ClusteringConfig
from club_news.storage.models import (
    NewsItemRecord,
    StoryMemberRecord,
    StoryRecord,
    utcnow,
)

_TOKEN_RE = re.compile(r"[a-z0-9\u4e00-\u9fff]+")


def cluster_stories(
    session: Session,
    *,
    club_id: str,
    rules: ClusteringConfig,
) -> tuple[int, int]:
    """(Re)build stories for a club; returns (created, total)."""
    rows = list(
        session.scalars(
            select(NewsItemRecord)
            .where(NewsItemRecord.club_id == club_id)
            .order_by(NewsItemRecord.published_at.asc().nulls_last())
        )
    )
    if rows:
        item_ids = [row.id for row in rows]
        session.execute(
            delete(StoryMemberRecord).where(StoryMemberRecord.news_item_id.in_(item_ids))
        )
        session.execute(delete(StoryRecord).where(StoryRecord.club_id == club_id))

    groups = _cluster(rows, rules)
    for group in groups:
        first = group[0]
        story = StoryRecord(
            club_id=club_id,
            title=first.title,
            status="new",
            first_seen_at=first.published_at or first.collected_at,
            last_seen_at=first.published_at or first.collected_at,
            data={"source_ids": sorted({item.source_id for item in group})},
        )
        session.add(story)
        session.flush()
        for item in group:
            session.add(
                StoryMemberRecord(
                    story_id=story.id,
                    news_item_id=item.id,
                    role="source",
                    added_at=utcnow(),
                )
            )
    session.flush()
    return len(groups), len(groups)


def update_story_lifecycle(
    session: Session,
    *,
    club_id: str,
    rules: ClusteringConfig,
) -> int:
    """Refresh story statuses (official/active/stale)."""
    now = utcnow()
    updated = 0
    for story in session.scalars(select(StoryRecord).where(StoryRecord.club_id == club_id)):
        member_ids = [
            row.news_item_id
            for row in session.scalars(
                select(StoryMemberRecord).where(StoryMemberRecord.story_id == story.id)
            )
        ]
        items: list[NewsItemRecord] = []
        if member_ids:
            items = list(
                session.scalars(select(NewsItemRecord).where(NewsItemRecord.id.in_(member_ids)))
            )
        latest = max(
            (item.published_at or item.collected_at for item in items),
            default=None,
        )
        if latest is not None:
            story.last_seen_at = latest
        official = any(item.source_id == "inter_official_news" for item in items)
        if official:
            story.status = "official"
        elif story.last_seen_at is not None and story.last_seen_at < now - timedelta(
            days=rules.stale_days
        ):
            story.status = "stale"
        elif story.status == "new":
            story.status = "active"
        updated += 1
    session.flush()
    return updated


def _tokens(text: str) -> set[str]:
    return set(_TOKEN_RE.findall(text.lower()))


def _similar(left: str, right: str, rules: ClusteringConfig) -> bool:
    # 模板标题的大部分词相同也不能掩盖不同人物、对手或比分。
    numbers_left = set(re.findall(r"\b\d+\b", left))
    numbers_right = set(re.findall(r"\b\d+\b", right))
    if numbers_left and numbers_right and numbers_left != numbers_right:
        return False
    entities_left = _title_entities(left)
    entities_right = _title_entities(right)
    if entities_left and entities_right and entities_left != entities_right:
        return False
    shared = len(_tokens(left) & _tokens(right))
    if shared < rules.min_shared_tokens:
        return False
    return fuzz.token_sort_ratio(left, right) / 100 >= rules.title_similarity_threshold


def _title_entities(title: str) -> set[str]:
    """保守比较标题大写词; 无法识别时仍受同源/时间/相似度约束。"""
    return {
        match.group().casefold()
        for match in re.finditer(r"\b[A-ZÀ-ÖØ-Þ][A-Za-zÀ-ÖØ-öø-ÿ0-9]*\b", title)
    }


def _cluster(
    rows: Sequence[NewsItemRecord],
    rules: ClusteringConfig,
) -> list[list[NewsItemRecord]]:
    superseded = {row.data.get("supersedes_news_item_id") for row in rows if row.data}
    groups: list[list[NewsItemRecord]] = []
    for row in rows:
        if row.id in superseded:
            continue
        # 同 URL 只属于一个 Story; 不再分别按 URL/body 建重叠组。
        exact = next(
            (
                group
                for group in groups
                if any(
                    row.canonical_url and row.canonical_url == member.canonical_url
                    for member in group
                )
            ),
            None,
        )
        if exact is not None:
            exact.append(row)
            continue
        for group in groups:
            # 全组兼容, 防止 A≈B≈C 把不同人物/比赛串成一个事件。
            if all(_same_event(row, member, rules) for member in group):
                group.append(row)
                break
        else:
            groups.append([row])
    return groups


def _same_event(left: NewsItemRecord, right: NewsItemRecord, rules: ClusteringConfig) -> bool:
    left_time = left.published_at or left.collected_at
    right_time = right.published_at or right.collected_at
    if abs(left_time - right_time) > timedelta(hours=rules.max_story_span_hours):
        return False
    if left.body_hash and left.normalized_body and left.body_hash == right.body_hash:
        return True
    if left.source_id == right.source_id and not rules.allow_same_source_fuzzy_merge:
        return False
    return _similar(left.title, right.title, rules)
