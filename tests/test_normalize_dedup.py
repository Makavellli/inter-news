"""Normalization and exact-duplicate candidate tests."""

from __future__ import annotations

from datetime import UTC, datetime
from pathlib import Path

from sqlalchemy import func, select
from sqlalchemy.orm import Session, sessionmaker

from club_news.config.loader import load_config
from club_news.domain.news import NewsItem
from club_news.pipeline.deduper import dedupe_club
from club_news.pipeline.normalizer import normalize_club
from club_news.storage.db import create_engine, create_session_factory
from club_news.storage.migrations import upgrade_to_head
from club_news.storage.models import DedupCandidateRecord, NewsItemRecord
from club_news.storage.repository import NewsItemRepository

NOW = datetime.now(UTC)


def _item(
    source_id: str,
    *,
    title: str,
    body: str,
    url: str,
    external_id: str,
) -> NewsItem:
    return NewsItem(
        club_id="inter",
        source_id=source_id,
        source_name=source_id,
        source_type="rss",
        title=title,
        url=url,
        canonical_url=url,
        external_id=external_id,
        content=body,
        published_at=NOW,
        collected_at=NOW,
    )


def _seed(
    tmp_db_url: str,
    items: list[NewsItem],
) -> sessionmaker[Session]:
    upgrade_to_head(tmp_db_url)
    session_factory = create_session_factory(create_engine(tmp_db_url))
    with session_factory() as session:
        NewsItemRepository(session).upsert(items)
        session.commit()
    return session_factory


def test_normalize_club_sets_hash_and_versions(tmp_config_dir: Path, tmp_db_url: str) -> None:
    session_factory = _seed(
        tmp_db_url,
        [
            _item(
                "inter_official_news",
                title="Story one",
                body="  Same   body\u00a0text  ",
                url="https://www.inter.it/en/news/story?utm_source=rss&b=1",
                external_id="a-1",
            ),
            _item(
                "fcinternews",
                title="Story two",
                body="Same body text",
                url="https://www.fcinternews.it/news/story",
                external_id="b-1",
            ),
        ],
    )
    bundle = load_config(tmp_config_dir)

    with session_factory() as session:
        updated = normalize_club(session, club_id="inter", rules=bundle.normalization)
        session.commit()
        assert updated == 2

    with session_factory() as session:
        rows = list(session.scalars(select(NewsItemRecord).order_by(NewsItemRecord.source_id)))
        assert len(rows) == 2
        assert rows[0].body_hash == rows[1].body_hash
        assert rows[0].body_hash is not None
        assert rows[0].normalized_body == "Same body text"
        assert rows[0].url_normalization_version == "1"
        assert rows[0].text_normalization_version == "1"

        inter_row = next(row for row in rows if row.source_id == "inter_official_news")
        assert inter_row.canonical_url == "https://www.inter.it/en/news/story?b=1"

    with session_factory() as session:
        updated_again = normalize_club(session, club_id="inter", rules=bundle.normalization)
        assert updated_again == 0


def test_dedupe_creates_content_hash_candidate(tmp_config_dir: Path, tmp_db_url: str) -> None:
    session_factory = _seed(
        tmp_db_url,
        [
            _item(
                "inter_official_news",
                title="A",
                body="identical body",
                url="https://a.example/x",
                external_id="a-1",
            ),
            _item(
                "fcinternews",
                title="B",
                body="identical body",
                url="https://b.example/y",
                external_id="b-1",
            ),
        ],
    )
    bundle = load_config(tmp_config_dir)

    with session_factory() as session:
        normalize_club(session, club_id="inter", rules=bundle.normalization)
        created = dedupe_club(
            session, club_id="inter", rules_version=bundle.normalization.rules_version
        )
        session.commit()
        assert created == 1

    with session_factory() as session:
        count = session.scalar(select(func.count()).select_from(DedupCandidateRecord))
        assert count == 1
        reason = session.scalar(select(DedupCandidateRecord.reason))
        assert reason == "content_hash"

    with session_factory() as session:
        created_again = dedupe_club(
            session, club_id="inter", rules_version=bundle.normalization.rules_version
        )
        assert created_again == 0


def test_dedupe_canonical_url_candidate(tmp_config_dir: Path, tmp_db_url: str) -> None:
    session_factory = _seed(
        tmp_db_url,
        [
            _item(
                "inter_official_news",
                title="A",
                body="body one",
                url="https://example.com/story?utm_source=x",
                external_id="a-1",
            ),
            _item(
                "fcinternews",
                title="B",
                body="body two",
                url="https://example.com/story",
                external_id="b-1",
            ),
        ],
    )
    bundle = load_config(tmp_config_dir)

    with session_factory() as session:
        normalize_club(session, club_id="inter", rules=bundle.normalization)
        created = dedupe_club(
            session, club_id="inter", rules_version=bundle.normalization.rules_version
        )
        session.commit()
        assert created == 1

    with session_factory() as session:
        reason = session.scalar(select(DedupCandidateRecord.reason))
        assert reason == "canonical_url"


def test_no_candidate_for_different_bodies(tmp_config_dir: Path, tmp_db_url: str) -> None:
    session_factory = _seed(
        tmp_db_url,
        [
            _item(
                "inter_official_news",
                title="A",
                body="body one",
                url="https://a.example/x",
                external_id="a-1",
            ),
            _item(
                "fcinternews",
                title="B",
                body="body two completely different",
                url="https://b.example/y",
                external_id="b-1",
            ),
        ],
    )
    bundle = load_config(tmp_config_dir)

    with session_factory() as session:
        normalize_club(session, club_id="inter", rules=bundle.normalization)
        created = dedupe_club(
            session, club_id="inter", rules_version=bundle.normalization.rules_version
        )
        assert created == 0
