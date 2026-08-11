# 中文业务说明: 事实账本, 候选必须绑定证据, 冲突分组保留。

"""Fact ledger stage: rule + AI candidates, evidence binding and conflicts."""

from __future__ import annotations

import re
import uuid
from collections.abc import Sequence

from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from club_news.ai.base import AIProvider, FactCandidate
from club_news.storage.models import (
    FactEvidenceRecord,
    FactRecord,
    NewsItemRecord,
    StoryMemberRecord,
    StoryRecord,
)

_CLOSE_RE = re.compile(r"close to (?:a )?(?:deal|signing)|nearing a deal", re.IGNORECASE)
_OFF_RE = re.compile(r"deal off|not joining|collapsed", re.IGNORECASE)
_OFFICIAL_RE = re.compile(r"\bofficial\b|\bufficiale\b|\bcomunicato\b", re.IGNORECASE)
_FEE_RE = re.compile(r"€\s?(\d+(?:\.\d+)?)\s?m", re.IGNORECASE)
_TRANSFER_RE = re.compile(
    r"\b(?:agreed|signed|bid|offer|accordo|intesa|mercato|trattativa|ingaggio)\b",
    re.IGNORECASE,
)
_AVAILABILITY_RE = re.compile(
    r"\b(?:injur|infortunio|sidelined|suspended|ruled out|out of action)\b",
    re.IGNORECASE,
)
_MATCH_RE = re.compile(
    r"\b(?:lineup|kickoff|starting xi|result|score|vittoria|sconfitta|risultato)\b",
    re.IGNORECASE,
)


def build_facts(
    session: Session,
    *,
    club_id: str,
    provider: AIProvider,
) -> tuple[int, int]:
    """(Re)build facts with evidence; returns (created, conflict_groups)."""
    existing_ids = list(session.scalars(select(FactRecord.id).where(FactRecord.club_id == club_id)))
    if existing_ids:
        session.execute(
            delete(FactEvidenceRecord).where(FactEvidenceRecord.fact_id.in_(existing_ids))
        )
        session.execute(delete(FactRecord).where(FactRecord.club_id == club_id))

    created = 0
    conflict_groups = 0
    stories = list(session.scalars(select(StoryRecord).where(StoryRecord.club_id == club_id)))
    for story in stories:
        member_ids = [
            row.news_item_id
            for row in session.scalars(
                select(StoryMemberRecord).where(StoryMemberRecord.story_id == story.id)
            )
        ]
        members = (
            list(session.scalars(select(NewsItemRecord).where(NewsItemRecord.id.in_(member_ids))))
            if member_ids
            else []
        )
        by_id = {member.id: member for member in members}

        candidates = _rule_candidates(story, members)
        candidates.extend(provider.extract_fact_candidates(story, members))

        story_facts: list[FactRecord] = []
        for candidate in candidates:
            member = by_id.get(candidate.news_item_id)
            if member is None:
                continue  # never write a fact without bound evidence
            fact = FactRecord(
                story_id=story.id,
                club_id=club_id,
                statement=candidate.statement,
                category=candidate.category,
                status="draft",
                source_type=candidate.source_type,
                data={"role": candidate.role, "contradicts": candidate.contradicts},
            )
            session.add(fact)
            session.flush()
            session.add(
                FactEvidenceRecord(
                    fact_id=fact.id,
                    news_item_id=member.id,
                    role=candidate.role,
                    url=member.url,
                    snippet=member.title,
                )
            )
            story_facts.append(fact)
            created += 1

        conflict_groups += _group_contradictions(story_facts)
    session.flush()
    return created, conflict_groups


def _rule_candidates(
    story: StoryRecord,
    members: Sequence[NewsItemRecord],
) -> list[FactCandidate]:
    candidates: list[FactCandidate] = []
    for member in members:
        text = (member.content or "") + " " + (member.summary or "")
        if _CLOSE_RE.search(text):
            candidates.append(
                FactCandidate(
                    statement=f"{story.title}: deal close",
                    category="transfer",
                    news_item_id=member.id,
                )
            )
        if _OFF_RE.search(text):
            candidates.append(
                FactCandidate(
                    statement=f"{story.title}: deal off",
                    category="transfer",
                    news_item_id=member.id,
                    contradicts=True,
                )
            )
        if _OFFICIAL_RE.search(text):
            candidates.append(
                FactCandidate(
                    statement=f"{story.title}: official confirmation",
                    category="official",
                    news_item_id=member.id,
                    source_type="official",
                )
            )
        fee = _FEE_RE.search(text)
        if fee:
            candidates.append(
                FactCandidate(
                    statement=f"Transfer fee around EUR {fee.group(1)} million",
                    category="transfer_fee",
                    news_item_id=member.id,
                )
            )
        if _TRANSFER_RE.search(text) and not _CLOSE_RE.search(text):
            candidates.append(
                FactCandidate(
                    statement=f"{story.title}: transfer development",
                    category="transfer",
                    news_item_id=member.id,
                )
            )
        if _AVAILABILITY_RE.search(text):
            candidates.append(
                FactCandidate(
                    statement=f"{story.title}: availability update",
                    category="availability",
                    news_item_id=member.id,
                )
            )
        if _MATCH_RE.search(text):
            candidates.append(
                FactCandidate(
                    statement=f"{story.title}: match development",
                    category="match",
                    news_item_id=member.id,
                )
            )
    return _dedupe_candidates(candidates)


def _dedupe_candidates(candidates: list[FactCandidate]) -> list[FactCandidate]:
    """同一来源内按 (类别, 陈述) 去重, 避免规则叠加产生伪冲突组。"""
    seen: set[tuple[str, str]] = set()
    result: list[FactCandidate] = []
    for candidate in candidates:
        key = (candidate.category, candidate.statement)
        if key in seen:
            continue
        seen.add(key)
        result.append(candidate)
    return result


def _group_contradictions(facts: list[FactRecord]) -> int:
    groups = 0
    by_category: dict[str, list[FactRecord]] = {}
    for fact in facts:
        by_category.setdefault(fact.category, []).append(fact)
    for category_facts in by_category.values():
        distinct = {fact.statement for fact in category_facts}
        if len(distinct) > 1:
            group_id = str(uuid.uuid4())
            for fact in category_facts:
                fact.contradiction_group_id = group_id
                fact.status = "conflict"
            groups += 1
    return groups
