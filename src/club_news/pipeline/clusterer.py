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
    shared = len(_tokens(left) & _tokens(right))
    if shared < rules.min_shared_tokens:
        return False
    return fuzz.token_sort_ratio(left, right) / 100 >= rules.title_similarity_threshold


def _cluster(
    rows: Sequence[NewsItemRecord],
    rules: ClusteringConfig,
) -> list[list[NewsItemRecord]]:
    groups: list[list[NewsItemRecord]] = []
    used: set[str] = set()

    by_key: dict[tuple[str, str], list[NewsItemRecord]] = {}
    for row in rows:
        by_key.setdefault(("url", row.canonical_url), []).append(row)
        if row.body_hash is not None:
            by_key.setdefault(("body", row.body_hash), []).append(row)
    for group in by_key.values():
        if len(group) > 1:
            groups.append(group)
            used.update(item.id for item in group)

    for row in rows:
        if row.id in used:
            continue
        placed = False
        for group in groups:
            if any(_similar(row.title, member.title, rules) for member in group):
                group.append(row)
                used.add(row.id)
                placed = True
                break
        if not placed:
            groups.append([row])
            used.add(row.id)
    return groups
