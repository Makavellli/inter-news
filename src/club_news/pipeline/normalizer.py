# 中文业务说明: URL/正文规范化与内容 hash, 按规则版本幂等。

"""Normalization stage: versioned URL/text normalization and content hash."""

from __future__ import annotations

from sqlalchemy import select
from sqlalchemy.orm import Session

from club_news.config.models import NormalizationConfig
from club_news.extraction.normalize_text import content_hash, normalize_text
from club_news.extraction.normalize_url import normalize_url
from club_news.storage.models import NewsItemRecord


def normalize_club(
    session: Session,
    *,
    club_id: str,
    rules: NormalizationConfig,
) -> int:
    """Normalize all club rows and stamp the applied rules version."""
    rows = list(session.scalars(select(NewsItemRecord).where(NewsItemRecord.club_id == club_id)))
    updated = 0
    tracking = set(rules.url.tracking_params)
    for row in rows:
        canonical = normalize_url(row.url, tracking_params=tracking)
        normalized_title = normalize_text(row.title, normalize_unicode=rules.text.normalize_unicode)
        normalized_body = normalize_text(
            row.content or row.summary, normalize_unicode=rules.text.normalize_unicode
        )
        digest = content_hash(normalized_body) if normalized_body else None
        if (
            row.canonical_url == canonical
            and row.normalized_title == normalized_title
            and row.normalized_body == normalized_body
            and row.body_hash == digest
            and row.url_normalization_version == rules.rules_version
            and row.time_normalization_version == rules.rules_version
            and row.text_normalization_version == rules.rules_version
        ):
            continue
        row.canonical_url = canonical
        row.normalized_title = normalized_title
        row.normalized_body = normalized_body
        row.body_hash = digest
        row.url_normalization_version = rules.rules_version
        row.time_normalization_version = rules.rules_version
        row.text_normalization_version = rules.rules_version
        updated += 1
    session.flush()
    return updated
