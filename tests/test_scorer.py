"""Scoring and editorial policy tests."""

from __future__ import annotations

from datetime import UTC, datetime
from pathlib import Path

from sqlalchemy import select
from sqlalchemy.orm import Session, sessionmaker

from club_news.config.loader import load_config
from club_news.domain.news import NewsItem
from club_news.pipeline.clusterer import cluster_stories
from club_news.pipeline.provenance import analyze_provenance
from club_news.pipeline.scorer import score_stories
from club_news.storage.db import create_engine, create_session_factory
from club_news.storage.migrations import upgrade_to_head
from club_news.storage.models import StoryDecisionRecord
from club_news.storage.repository import NewsItemRepository

NOW = datetime.now(UTC)


def _item(source_id: str, external_id: str, title: str, content: str) -> NewsItem:
    return NewsItem(
        club_id="inter",
        source_id=source_id,
        source_name=source_id,
        source_type="rss" if source_id != "inter_official_news" else "webpage",
        title=title,
        url=f"https://example.com/{external_id}",
        canonical_url=f"https://example.com/{external_id}",
        external_id=external_id,
        content=content,
        published_at=NOW,
        collected_at=NOW,
    )


def _seed(tmp_db_url: str, items: list[NewsItem]) -> sessionmaker[Session]:
    upgrade_to_head(tmp_db_url)
    session_factory = create_session_factory(create_engine(tmp_db_url))
    with session_factory() as session:
        NewsItemRepository(session).upsert(items)
        session.commit()
    return session_factory


def test_scoring_levels(tmp_config_dir: Path, tmp_db_url: str) -> None:
    session_factory = _seed(
        tmp_db_url,
        [
            _item(
                "inter_official_news",
                "a",
                "Official Inter signing",
                "Official: Inter completed the signing.",
            ),
            _item(
                "fcinternews",
                "b",
                "Romano reports Inter transfer",
                "According to Fabrizio Romano, the transfer fee is agreed.",
            ),
            _item("fcinternews", "c", "Inter training report", "The team trained this morning."),
        ],
    )
    bundle = load_config(tmp_config_dir)

    with session_factory() as session:
        cluster_stories(session, club_id="inter", rules=bundle.clustering)
        analyze_provenance(session, club_id="inter", reporters=bundle.reporters)
        scored = score_stories(session, club_id="inter", rules=bundle.scoring)
        session.commit()
        assert scored == 3

    with session_factory() as session:
        decisions = list(
            session.scalars(select(StoryDecisionRecord).order_by(StoryDecisionRecord.importance))
        )
        assert len(decisions) == 3

        main = next(d for d in decisions if d.publish_level == "main")
        assert main.qualifier is False
        assert main.confidence == 1.0

        brief = next(d for d in decisions if d.publish_level == "brief")
        assert brief.qualifier is True
        assert brief.explanation["requires_qualifier"] is True

        hold = next(d for d in decisions if d.publish_level == "hold")
        assert hold.confidence == bundle.scoring.confidence.weights.unknown

    with session_factory() as session:
        scored_again = score_stories(session, club_id="inter", rules=bundle.scoring)
        session.commit()
        assert scored_again == 3

    with session_factory() as session:
        count = len(list(session.scalars(select(StoryDecisionRecord))))
        assert count == 3
