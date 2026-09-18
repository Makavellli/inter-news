"""校准信号采集: 从人工纠偏动作与发布决策中提取分类/排序偏差。

确定性 Python, 不调用 LLM。输出结构化的"已记录"信号:
- review_disagreements: 人工 review 动作与规则分类/模块的偏差(可反哺关键词/权重);
- held_commentary: 待完善来源画像的名宿/媒体言论类 Story(当前多因 provenance 缺失被 HOLD)。
"""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from club_news.storage.models import (
    NewsItemRecord,
    ReviewActionRecord,
    StoryClassificationRecord,
    StoryDecisionRecord,
    StoryMemberRecord,
    StoryRecord,
)

_COMMENT_CATEGORIES = ("press", "general")


def collect_calibration_signals(
    session: Session,
    *,
    club_id: str,
    business_date: str | None = None,
    lookback_days: int = 14,
) -> dict[str, Any]:
    """采集两类信号: 人工纠偏与待完善的名宿/媒体言论。"""
    disagreements = _review_disagreements(session, club_id=club_id, business_date=business_date)
    held = _held_commentary(session, club_id=club_id, lookback_days=lookback_days)
    return {
        "generated_at": datetime.now(UTC).isoformat(),
        "club_id": club_id,
        "lookback_days": lookback_days,
        "review_disagreements": disagreements,
        "held_commentary": held,
    }


def _review_disagreements(
    session: Session,
    *,
    club_id: str,
    business_date: str | None,
) -> list[dict[str, Any]]:
    query = select(ReviewActionRecord).where(ReviewActionRecord.club_id == club_id)
    if business_date is not None:
        query = query.where(ReviewActionRecord.business_date == business_date)
    rows: list[dict[str, Any]] = []
    for action in session.scalars(query.order_by(ReviewActionRecord.created_at.desc()).limit(500)):
        story = session.get(StoryRecord, action.story_id)
        if story is None:
            continue
        classification = session.scalar(
            select(StoryClassificationRecord)
            .where(StoryClassificationRecord.story_id == action.story_id)
            .order_by(StoryClassificationRecord.created_at.desc())
            .limit(1)
        )
        rows.append(
            {
                "story_id": action.story_id,
                "business_date": action.business_date,
                "title": story.title,
                "title_zh": story.title_zh,
                "action": action.action,
                "module_id": action.module_id,
                "reason": action.reason,
                "operator": action.operator,
                "rule_category": classification.category if classification else None,
                "rule_topics": list(classification.topics) if classification else [],
            }
        )
    return rows


def _held_commentary(
    session: Session,
    *,
    club_id: str,
    lookback_days: int,
) -> list[dict[str, Any]]:
    since = datetime.now(UTC) - timedelta(days=lookback_days)
    rows: list[dict[str, Any]] = []
    decisions = session.scalars(
        select(StoryDecisionRecord).where(
            StoryDecisionRecord.club_id == club_id,
            StoryDecisionRecord.publish_level == "hold",
        )
    )
    for decision in decisions:
        classification = session.scalar(
            select(StoryClassificationRecord)
            .where(StoryClassificationRecord.story_id == decision.story_id)
            .order_by(StoryClassificationRecord.created_at.desc())
            .limit(1)
        )
        if classification is None or classification.category not in _COMMENT_CATEGORIES:
            continue
        story = session.get(StoryRecord, decision.story_id)
        if story is None:
            continue
        member_ids = list(
            session.scalars(
                select(StoryMemberRecord.news_item_id).where(
                    StoryMemberRecord.story_id == decision.story_id
                )
            )
        )
        recent = False
        if member_ids:
            recent = (
                session.scalar(
                    select(func.count())
                    .select_from(NewsItemRecord)
                    .where(
                        NewsItemRecord.id.in_(member_ids),
                        NewsItemRecord.collected_at >= since,
                    )
                )
                or 0
            ) > 0
        if not recent:
            continue
        rows.append(
            {
                "story_id": decision.story_id,
                "title": story.title,
                "title_zh": story.title_zh,
                "category": classification.category,
                "confidence": decision.confidence,
                "note": "名宿/媒体言论: 缺 reporter provenance 或低于阈值, 待完善画像后纳入",
            }
        )
    return rows
