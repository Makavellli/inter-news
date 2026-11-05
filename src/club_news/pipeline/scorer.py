# 中文业务说明: 置信度与重要度分离, 输出可解释的发布层级。

"""Scoring stage: confidence, importance and editorial publish level."""

from __future__ import annotations

import re
from collections.abc import Sequence

from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from club_news.config.models import ScoringConfig
from club_news.storage.models import (
    FactRecord,
    NewsItemRecord,
    ProvenanceEdgeRecord,
    StoryDecisionRecord,
    StoryMemberRecord,
    StoryRecord,
    utcnow,
)

_INJURY_RE = re.compile(r"injur|infortuni|knee|hamstring", re.IGNORECASE)
_TRANSFER_RE = re.compile(r"transfer|mercato|signing|deal|fee", re.IGNORECASE)


def score_stories(
    session: Session,
    *,
    club_id: str,
    rules: ScoringConfig,
    authority_source_ids: set[str] | None = None,
) -> int:
    """(Re)create audited decisions for every story of a club."""

    # 官方来源由配置的 authority 角色决定, 不硬编码具体信源。
    authority = authority_source_ids or {"inter_official_news"}

    session.execute(delete(StoryDecisionRecord).where(StoryDecisionRecord.club_id == club_id))

    stories = list(session.scalars(select(StoryRecord).where(StoryRecord.club_id == club_id)))
    for story in stories:
        member_ids = [
            row.news_item_id
            for row in session.scalars(
                select(StoryMemberRecord).where(StoryMemberRecord.story_id == story.id)
            )
        ]
        items: list[NewsItemRecord] = []
        origins: set[str] = set()
        if member_ids:
            items = list(
                session.scalars(select(NewsItemRecord).where(NewsItemRecord.id.in_(member_ids)))
            )
            origins = {
                str(row.reporter_id)
                for row in session.scalars(
                    select(ProvenanceEdgeRecord).where(
                        ProvenanceEdgeRecord.news_item_id.in_(member_ids),
                        ProvenanceEdgeRecord.relation == "origin",
                        ProvenanceEdgeRecord.reporter_id.is_not(None),
                    )
                )
            }
        has_conflict = (
            session.scalar(
                select(FactRecord.id)
                .where(FactRecord.story_id == story.id, FactRecord.status == "conflict")
                .limit(1)
            )
            is not None
        )
        official = any(item.source_id in authority for item in items)

        publishers = {
            item.source_id: rules.confidence.publisher_confidence[item.source_id]
            for item in items
            if item.source_id in rules.confidence.publisher_confidence
        }
        if has_conflict:
            confidence = rules.confidence.weights.conflict
        elif official:
            confidence = rules.confidence.weights.official
        elif len(origins) >= 2:
            confidence = rules.confidence.weights.two_independent
        elif len(origins) == 1:
            confidence = rules.confidence.weights.single_reported
        elif publishers:
            # 已配置媒体可作限定报道; 不冒充记者 origin, 多家转载也不升级为独立证实。
            confidence = max(publishers.values())
        else:
            confidence = rules.confidence.weights.unknown

        category = _category(story, items, authority)
        importance = float(
            getattr(rules.importance.weights, category, rules.importance.weights.other)
        )
        publish_level, qualifier = _level(
            confidence,
            importance,
            rules,
            single_source=not official and len(origins) < 2,
        )
        explanation = _explain(
            story,
            official=official,
            origins=len(origins),
            has_conflict=has_conflict,
            confidence=confidence,
            importance=importance,
            publish_level=publish_level,
            qualifier=qualifier,
        )
        explanation["publisher_confidence"] = publishers
        session.add(
            StoryDecisionRecord(
                story_id=story.id,
                club_id=club_id,
                confidence=confidence,
                importance=importance,
                publish_level=publish_level,
                rules_version=rules.confidence.rules_version,
                qualifier=qualifier,
                explanation=explanation,
                decided_at=utcnow(),
            )
        )
    session.flush()
    return len(stories)


def _category(
    story: StoryRecord,
    items: Sequence[NewsItemRecord],
    authority: set[str],
) -> str:
    if any(item.source_id in authority for item in items):
        return "official"
    text = " ".join(item.title for item in items)
    if _INJURY_RE.search(text):
        return "injury"
    if _TRANSFER_RE.search(text):
        return "transfer"
    return "other"


def _level(
    confidence: float,
    importance: float,
    rules: ScoringConfig,
    *,
    single_source: bool,
) -> tuple[str, bool]:
    c_t = rules.confidence.publish_thresholds
    i_t = rules.importance.publish_thresholds
    if c_t.brief is None or i_t.brief is None or confidence < c_t.brief or importance < i_t.brief:
        return "hold", False
    if (
        c_t.main is not None
        and i_t.headline is not None
        and confidence >= c_t.main
        and importance >= i_t.headline
    ):
        return "main", False
    if (
        c_t.news is not None
        and i_t.body is not None
        and confidence >= c_t.news
        and importance >= i_t.body
    ):
        return "news", single_source
    if importance >= (i_t.brief or 0):
        return "brief", single_source
    return "hold", False


def _explain(
    story: StoryRecord,
    *,
    official: bool,
    origins: int,
    has_conflict: bool,
    confidence: float,
    importance: float,
    publish_level: str,
    qualifier: bool,
) -> dict[str, object]:
    return {
        "story_id": story.id,
        "official": official,
        "independent_origins": origins,
        "has_conflict": has_conflict,
        "confidence": confidence,
        "importance": importance,
        "publish_level": publish_level,
        "requires_qualifier": qualifier,
        "reason": "single-source content must name its origin" if qualifier else None,
    }
