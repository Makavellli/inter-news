# 中文业务说明: 精确去重候选, 只标记不合并。

"""Exact duplicate candidate detection (mark only, no merging)."""

from __future__ import annotations

from typing import Any, cast

from sqlalchemy import select
from sqlalchemy.dialects.sqlite import insert as sqlite_insert
from sqlalchemy.engine import CursorResult
from sqlalchemy.orm import Session

from club_news.storage.models import DedupCandidateRecord, NewsItemRecord


def dedupe_club(
    session: Session,
    *,
    club_id: str,
    rules_version: str,
) -> int:
    """Create exact-duplicate candidate pairs for a club; nothing is merged."""
    rows = list(
        session.scalars(
            select(NewsItemRecord).where(
                NewsItemRecord.club_id == club_id,
                NewsItemRecord.body_hash.is_not(None),
            )
        )
    )
    by_hash: dict[str, list[NewsItemRecord]] = {}
    by_canonical: dict[str, list[NewsItemRecord]] = {}
    for row in rows:
        if row.body_hash is not None:
            by_hash.setdefault(row.body_hash, []).append(row)
        by_canonical.setdefault(row.canonical_url, []).append(row)

    candidates: list[dict[str, object]] = []
    seen: set[tuple[str, str]] = set()

    def add(left: NewsItemRecord, right: NewsItemRecord, reason: str) -> None:
        pair: tuple[str, str] = (left.id, right.id) if left.id <= right.id else (right.id, left.id)
        if pair in seen:
            return
        seen.add(pair)
        candidates.append(
            {
                "left_news_item_id": pair[0],
                "right_news_item_id": pair[1],
                "reason": reason,
                "rules_version": rules_version,
                "status": "candidate",
            }
        )

    for group in by_hash.values():
        for i in range(len(group)):
            for j in range(i + 1, len(group)):
                add(group[i], group[j], "content_hash")

    for group in by_canonical.values():
        for i in range(len(group)):
            for j in range(i + 1, len(group)):
                if group[i].external_id == group[j].external_id:
                    continue
                add(group[i], group[j], "canonical_url")

    if not candidates:
        return 0
    statement = sqlite_insert(DedupCandidateRecord).values(candidates)
    statement = statement.on_conflict_do_nothing(
        index_elements=[
            "left_news_item_id",
            "right_news_item_id",
            "reason",
            "rules_version",
        ]
    )
    result = cast(CursorResult[Any], session.execute(statement))
    session.flush()
    return max(result.rowcount or 0, 0)
