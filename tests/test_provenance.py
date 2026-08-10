"""Provenance rule and independent-origin tests."""

from __future__ import annotations

from datetime import UTC, datetime
from pathlib import Path

from sqlalchemy import func, select
from sqlalchemy.orm import Session, sessionmaker

from club_news.config.loader import load_config
from club_news.config.models import ReporterConfig
from club_news.domain.news import NewsItem
from club_news.pipeline.provenance import analyze_provenance
from club_news.storage.db import create_engine, create_session_factory
from club_news.storage.migrations import upgrade_to_head
from club_news.storage.models import NewsItemRecord, ProvenanceEdgeRecord
from club_news.storage.repository import NewsItemRepository

NOW = datetime.now(UTC)


def _item(source_id: str, external_id: str, content: str) -> NewsItem:
    return NewsItem(
        club_id="inter",
        source_id=source_id,
        source_name=source_id,
        source_type="rss",
        title="Story " + external_id,
        url=f"https://example.com/{external_id}",
        canonical_url=f"https://example.com/{external_id}",
        external_id=external_id,
        content=content,
        published_at=NOW,
        collected_at=NOW,
    )


def _seed(
    tmp_db_url: str,
    items: list[NewsItem],
) -> tuple[sessionmaker[Session], list[str]]:
    upgrade_to_head(tmp_db_url)
    session_factory = create_session_factory(create_engine(tmp_db_url))
    with session_factory() as session:
        NewsItemRepository(session).upsert(items)
        session.commit()
        ids = [
            row.id
            for row in session.scalars(select(NewsItemRecord).order_by(NewsItemRecord.external_id))
        ]
    return session_factory, ids


def test_provenance_rules_and_independent_origins(tmp_config_dir: Path, tmp_db_url: str) -> None:
    session_factory, ids = _seed(
        tmp_db_url,
        [
            _item(
                "fcinternews",
                "i1",
                "Come fa sapere Matteo Moretto attraverso il canale YouTube di Fabrizio Romano.",
            ),
            _item(
                "fcinternews",
                "i2",
                "According to Fabrizio Romano, Inter are close to a deal.",
            ),
            _item("fcinternews", "i3", "Fabrizio Romano reports the final fee."),
            _item("fcinternews", "i4", "Training report only."),
        ],
    )
    bundle = load_config(tmp_config_dir)
    reporters = [
        bundle.reporters[0],
        ReporterConfig(
            id="matteo_moretto",
            name="Matteo Moretto",
            aliases=["Moretto"],
            topics=["transfer"],
        ),
    ]

    with session_factory() as session:
        created, unknown = analyze_provenance(session, club_id="inter", reporters=reporters)
        session.commit()
        assert created == 9  # 4 publisher + 5 origin edges
        assert unknown == 1

    with session_factory() as session:
        total = session.scalar(select(func.count()).select_from(ProvenanceEdgeRecord))
        assert total == 9

        romano_ids = [ids[1], ids[2]]  # i2 and i3 cite only Romano
        independent = session.scalar(
            select(func.count(func.distinct(ProvenanceEdgeRecord.reporter_id))).where(
                ProvenanceEdgeRecord.news_item_id.in_(romano_ids),
                ProvenanceEdgeRecord.relation == "origin",
                ProvenanceEdgeRecord.reporter_id.is_not(None),
            )
        )
        assert independent == 1  # three articles all trace to Romano

        all_origins = session.scalar(
            select(func.count(func.distinct(ProvenanceEdgeRecord.reporter_id))).where(
                ProvenanceEdgeRecord.relation == "origin",
                ProvenanceEdgeRecord.reporter_id.is_not(None),
            )
        )
        assert all_origins == 2  # Romano + Moretto

        unknown_edges = session.scalar(
            select(func.count())
            .select_from(ProvenanceEdgeRecord)
            .where(ProvenanceEdgeRecord.method == "unknown")
        )
        assert unknown_edges == 1

    with session_factory() as session:
        created_again, _ = analyze_provenance(session, club_id="inter", reporters=reporters)
        session.commit()
        assert created_again == 9

    with session_factory() as session:
        total_again = session.scalar(select(func.count()).select_from(ProvenanceEdgeRecord))
        assert total_again == 9  # replaced, no duplicates
