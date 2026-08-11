"""Phase 11: Edition compose/render 与 StageArtifact 测试。"""

from __future__ import annotations

import json
from datetime import UTC, datetime
from pathlib import Path

from sqlalchemy import func, select
from sqlalchemy.orm import Session, sessionmaker

from club_news.config.loader import load_config
from club_news.domain.news import NewsItem
from club_news.pipeline.clusterer import cluster_stories
from club_news.pipeline.compose import compose_edition, render_edition_artifact
from club_news.pipeline.provenance import analyze_provenance
from club_news.pipeline.scorer import score_stories
from club_news.storage.db import create_engine, create_session_factory
from club_news.storage.migrations import upgrade_to_head
from club_news.storage.models import (
    EditionItemRecord,
    EditionModuleRecord,
    EditionRunRecord,
    RenderArtifactRecord,
    StageArtifactRecord,
)
from club_news.storage.repository import NewsItemRepository

NOW = datetime.now(UTC)
DATE = "2026-08-11"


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


def test_compose_and_render_phase11(tmp_config_dir: Path, tmp_db_url: str, tmp_path: Path) -> None:
    session_factory = _seed(
        tmp_db_url,
        [
            _item(
                "inter_official_news",
                "a",
                "Official Inter signing",
                "Official: Inter completed the signing for Player A.",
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
    outputs_root = tmp_path / "outputs"

    with session_factory() as session:
        cluster_stories(session, club_id="inter", rules=bundle.clustering)
        analyze_provenance(session, club_id="inter", reporters=bundle.reporters)
        score_stories(session, club_id="inter", rules=bundle.scoring)
        edition = compose_edition(
            session,
            club_id="inter",
            business_date=DATE,
            outputs_root=outputs_root,
            config_hash="cfg-1",
        )
        session.commit()
        edition_id = edition.id

    with session_factory() as session:
        runs = list(session.scalars(select(EditionRunRecord)))
        assert len(runs) == 1
        modules = list(
            session.scalars(
                select(EditionModuleRecord).where(EditionModuleRecord.edition_id == edition_id)
            )
        )
        assert {m.module_type for m in modules} == {"headline", "brief"}
        items = list(
            session.scalars(
                select(EditionItemRecord).where(
                    EditionItemRecord.edition_module_id.in_([m.id for m in modules])
                )
            )
        )
        assert len(items) == 2
        edition_path = (
            outputs_root
            / DATE
            / "inter"
            / "editions"
            / "daily-default"
            / edition_id
            / "edition.json"
        )
        assert edition_path.is_file()
        payload = json.loads(edition_path.read_text(encoding="utf-8"))
        assert payload["schema_version"] == "1"

    # 幂等: 同一身份重新 compose 只保留一份 Edition
    with session_factory() as session:
        compose_edition(
            session,
            club_id="inter",
            business_date=DATE,
            outputs_root=outputs_root,
            config_hash="cfg-1",
        )
        session.commit()

    with session_factory() as session:
        assert session.scalar(select(func.count()).select_from(EditionRunRecord)) == 1
        current_edition_id = session.scalar(select(EditionRunRecord.id))
        assert current_edition_id is not None

    # 确定性渲染
    with session_factory() as session:
        paths = render_edition_artifact(
            session,
            edition_id=current_edition_id,
            outputs_root=outputs_root,
            formats=("markdown", "html"),
        )
        session.commit()
        assert paths["markdown"].is_file()
        assert paths["html"].is_file()
        first_md = paths["markdown"].read_bytes()

    with session_factory() as session:
        assert session.scalar(select(func.count()).select_from(RenderArtifactRecord)) == 2
        types = set(session.scalars(select(StageArtifactRecord.artifact_type)))
        assert {"edition", "render"} <= types

    with session_factory() as session:
        paths2 = render_edition_artifact(
            session,
            edition_id=current_edition_id,
            outputs_root=outputs_root,
            formats=("markdown",),
        )
        session.commit()
        assert paths2["markdown"].read_bytes() == first_md
