"""Phase 15: 信源候选发现与人工审批(绝不直接启用生产采集)。"""

from __future__ import annotations

import re
from urllib.parse import urlparse

from sqlalchemy import select
from sqlalchemy.orm import Session

from club_news.storage.models import (
    NewsItemRecord,
    SourceCandidateEvidenceRecord,
    SourceCandidateRecord,
)

_URL_RE = re.compile(r"https?://([a-zA-Z0-9.-]+\.[a-z]{2,}(?:/[^\s'\"]*)?)", re.IGNORECASE)
_APPROVED = "approved"


def scan_source_candidates(
    session: Session,
    *,
    club_id: str,
    limit_items: int = 200,
) -> int:
    """从已启用文章内容中的外链发现候选域名; 只写入 candidate, 不创建生产 Source。"""
    items = list(
        session.scalars(
            select(NewsItemRecord)
            .where(NewsItemRecord.club_id == club_id)
            .order_by(NewsItemRecord.collected_at.desc())
            .limit(limit_items)
        )
    )
    existing_domains = set(
        session.scalars(
            select(SourceCandidateRecord.name).where(
                SourceCandidateRecord.kind == "domain",
                SourceCandidateRecord.club_id == club_id,
            )
        )
    )
    created = 0
    for item in items:
        text = f"{item.content or ''} {item.summary or ''}"
        for match in _URL_RE.finditer(text):
            domain = urlparse(match.group(0)).netloc.lower()
            if not domain or domain == urlparse(item.url or "").netloc.lower():
                continue
            if domain in existing_domains:
                continue
            candidate = SourceCandidateRecord(
                club_id=club_id,
                kind="domain",
                name=domain,
                homepage_url=f"https://{domain}",
                status="discovered",
                discovery_method="article_links",
            )
            session.add(candidate)
            session.flush()
            session.add(
                SourceCandidateEvidenceRecord(
                    candidate_id=candidate.id,
                    evidence_type="link",
                    value=domain,
                    url=item.url,
                )
            )
            existing_domains.add(domain)
            created += 1
    session.flush()
    return created


def add_candidate(
    session: Session,
    *,
    club_id: str,
    name: str,
    kind: str,
    operator: str,
    homepage_url: str | None = None,
) -> SourceCandidateRecord:
    """人工提交候选(去重后新增或复用)。"""
    candidate = session.scalar(
        select(SourceCandidateRecord).where(
            SourceCandidateRecord.club_id == club_id,
            SourceCandidateRecord.kind == kind,
            SourceCandidateRecord.name == name,
        )
    )
    if candidate is None:
        candidate = SourceCandidateRecord(
            club_id=club_id,
            kind=kind,
            name=name,
            homepage_url=homepage_url,
            status="discovered",
            discovery_method="manual",
        )
        session.add(candidate)
        session.flush()
    session.add(
        SourceCandidateEvidenceRecord(
            candidate_id=candidate.id,
            evidence_type="manual",
            value=name,
            operator=operator,
        )
    )
    session.flush()
    return candidate


def approve_candidate(
    session: Session,
    *,
    candidate_id: str,
    operator: str,
    dossier_value: str | None = None,
) -> SourceCandidateRecord:
    """审批候选: 必须先完成 Dossier(ToS/robots/版权结论), 否则拒绝。"""
    candidate = session.get(SourceCandidateRecord, candidate_id)
    if candidate is None:
        raise ValueError(f"candidate not found: {candidate_id}")
    has_dossier = session.scalar(
        select(SourceCandidateEvidenceRecord.id).where(
            SourceCandidateEvidenceRecord.candidate_id == candidate_id,
            SourceCandidateEvidenceRecord.evidence_type == "dossier",
        )
    )
    if not has_dossier and not dossier_value:
        raise ValueError("候选未完成 Dossier, 不能批准进入生产采集")
    if not has_dossier:
        session.add(
            SourceCandidateEvidenceRecord(
                candidate_id=candidate_id,
                evidence_type="dossier",
                value=dossier_value or "",
                operator=operator,
            )
        )
    candidate.status = _APPROVED
    session.flush()
    return candidate


def list_candidates(
    session: Session,
    *,
    club_id: str,
    status: str | None = None,
) -> list[SourceCandidateRecord]:
    query = select(SourceCandidateRecord).where(SourceCandidateRecord.club_id == club_id)
    if status:
        query = query.where(SourceCandidateRecord.status == status)
    return list(session.scalars(query.order_by(SourceCandidateRecord.created_at.desc())))
