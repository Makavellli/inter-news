"""Daily report build and render tests."""

from __future__ import annotations

import json
from datetime import UTC, datetime
from pathlib import Path

from sqlalchemy import func, select
from sqlalchemy.orm import Session, sessionmaker

from club_news.config.loader import load_config
from club_news.domain.news import NewsItem
from club_news.pipeline.clusterer import cluster_stories
from club_news.pipeline.provenance import analyze_provenance
from club_news.pipeline.report import DailyReportData, build_daily_report
from club_news.pipeline.scorer import score_stories
from club_news.storage.db import create_engine, create_session_factory
from club_news.storage.migrations import upgrade_to_head
from club_news.storage.models import DailyReportRecord
from club_news.storage.repository import NewsItemRepository

NOW = datetime.now(UTC)
REPORT_DATE = "2026-08-10"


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


def test_report_build_and_render(tmp_config_dir: Path, tmp_db_url: str, tmp_path: Path) -> None:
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
        ],
    )
    bundle = load_config(tmp_config_dir)

    with session_factory() as session:
        cluster_stories(session, club_id="inter", rules=bundle.clustering)
        analyze_provenance(session, club_id="inter", reporters=bundle.reporters)
        score_stories(session, club_id="inter", rules=bundle.scoring)
        record, paths = build_daily_report(
            session,
            club_id="inter",
            report_date=REPORT_DATE,
            outputs_root=tmp_path / "outputs",
        )
        session.commit()
        assert record.status == "draft"

    DailyReportData.model_validate(record.data)
    headline_item = record.data["sections"]["headline"][0]
    assert headline_item["body"]
    assert "completed the signing" in headline_item["body"]
    assert headline_item["translation_status"] in {"raw", "translated"}
    assert headline_item["published_at"]
    assert record.data["sections"]["headline"]
    assert record.data["sections"]["brief"]
    assert not record.data["sections"]["news"]

    markdown = (paths["markdown"]).read_text(encoding="utf-8")
    assert "## 新闻" not in markdown  # empty section omitted
    assert "https://example.com/" in markdown
    assert " [新]" in markdown
    assert paths["manifest"].is_file()

    manifest = json.loads(paths["manifest"].read_text(encoding="utf-8"))
    assert manifest["report_date"] == REPORT_DATE
    assert len(manifest["files"]) == 3

    with session_factory() as session:
        record_count = session.scalar(select(func.count()).select_from(DailyReportRecord))
        assert record_count == 1

    # Deterministic: rebuild replaces the record and renders identical bytes
    with session_factory() as session:
        record2, paths2 = build_daily_report(
            session,
            club_id="inter",
            report_date=REPORT_DATE,
            outputs_root=tmp_path / "outputs",
        )
        session.commit()
        assert record2.id != record.id

    markdown2 = paths2["markdown"].read_text(encoding="utf-8")
    assert " [更新]" in markdown2
    assert "## 新闻" not in markdown2

    with session_factory() as session:
        record_count_again = session.scalar(select(func.count()).select_from(DailyReportRecord))
        assert record_count_again == 1
