# 中文业务说明: 来源追踪, 区分发布者/原始记者/转载。

"""Provenance stage: publisher and origin/reporter edges from article text."""

from __future__ import annotations

import re
from collections.abc import Sequence

from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from club_news.config.models import ReporterConfig
from club_news.storage.models import NewsItemRecord, ProvenanceEdgeRecord

_WORD_BOUNDARY = re.compile(r"(?<!\w)({escaped})(?!\w)", re.IGNORECASE)
_SNIPPET_RADIUS = 100


def analyze_provenance(
    session: Session,
    *,
    club_id: str,
    reporters: Sequence[ReporterConfig],
) -> tuple[int, int]:
    """(Re)derive provenance edges for a club; returns (created, unknown_origins)."""
    rows = list(session.scalars(select(NewsItemRecord).where(NewsItemRecord.club_id == club_id)))
    item_ids = [row.id for row in rows]
    if item_ids:
        session.execute(
            delete(ProvenanceEdgeRecord).where(ProvenanceEdgeRecord.news_item_id.in_(item_ids))
        )

    created = 0
    unknown = 0
    for row in rows:
        text = "\n".join(part for part in (row.title, row.summary, row.content) if part)
        session.add(
            ProvenanceEdgeRecord(
                news_item_id=row.id,
                club_id=club_id,
                relation="publisher",
                organization_id=row.source_id,
                method="rule",
                confidence=1.0,
            )
        )
        created += 1

        matches = _find_reporters(text, reporters)
        if matches:
            for reporter_id, reporter_name, alias in matches:
                session.add(
                    ProvenanceEdgeRecord(
                        news_item_id=row.id,
                        club_id=club_id,
                        relation="origin",
                        reporter_id=reporter_id,
                        reporter_name=reporter_name,
                        method="rule",
                        confidence=1.0,
                        evidence_snippet=_snippet(text, alias),
                    )
                )
                created += 1
        else:
            session.add(
                ProvenanceEdgeRecord(
                    news_item_id=row.id,
                    club_id=club_id,
                    relation="origin",
                    method="unknown",
                    confidence=0.0,
                )
            )
            created += 1
            unknown += 1
    session.flush()
    return created, unknown


def _find_reporters(
    text: str,
    reporters: Sequence[ReporterConfig],
) -> list[tuple[str, str, str]]:
    found: list[tuple[str, str, str]] = []
    for reporter in reporters:
        aliases = [reporter.name, *reporter.aliases]
        for alias in aliases:
            match = re.search(r"(?<!\w)" + re.escape(alias) + r"(?!\w)", text, re.IGNORECASE)
            if match:
                found.append((reporter.id, reporter.name, alias))
                break
    return found


def _snippet(text: str, alias: str) -> str:
    index = text.lower().find(alias.lower())
    if index < 0:
        return text[:_SNIPPET_RADIUS]
    start = max(0, index - 40)
    end = min(len(text), index + len(alias) + 60)
    return text[start:end].replace("\n", " ").strip()
