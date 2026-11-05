"""Phase 13: 人工编辑动作(ReviewAction)记录与查询。"""

from __future__ import annotations

from datetime import datetime

from sqlalchemy import select
from sqlalchemy.orm import Session

from club_news.storage.models import ReviewActionRecord

ALLOWED_ACTIONS = ("pin", "boost", "demote", "hide", "change_module", "reset")


def add_review_action(
    session: Session,
    *,
    club_id: str,
    business_date: str,
    story_id: str,
    action: str,
    operator: str,
    module_id: str | None = None,
    reason: str | None = None,
    expires_at: datetime | None = None,
) -> ReviewActionRecord:
    """记录一个人工编辑动作; 动作必须白名单内。"""
    if action not in ALLOWED_ACTIONS:
        raise ValueError(f"unknown review action: {action} (allowed: {ALLOWED_ACTIONS})")
    if action == "change_module" and not module_id:
        raise ValueError("change_module 需要 --module")
    record = ReviewActionRecord(
        club_id=club_id,
        business_date=business_date,
        story_id=story_id,
        action=action,
        module_id=module_id,
        target_position=None,
        reason=reason,
        operator=operator,
        expires_at=expires_at,
    )
    session.add(record)
    session.flush()
    return record


def list_review_actions(
    session: Session,
    *,
    club_id: str,
    business_date: str,
) -> list[ReviewActionRecord]:
    return list(
        session.scalars(
            select(ReviewActionRecord)
            .where(
                ReviewActionRecord.club_id == club_id,
                ReviewActionRecord.business_date == business_date,
            )
            .order_by(ReviewActionRecord.created_at)
        )
    )
