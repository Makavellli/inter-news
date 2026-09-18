"""Phase 13: 分类/Context/排序/人工编辑测试。"""

from __future__ import annotations

from datetime import UTC, datetime
from pathlib import Path

from sqlalchemy import select
from sqlalchemy.orm import Session, sessionmaker

from club_news.config.loader import load_config
from club_news.domain.news import NewsItem
from club_news.pipeline.classify import classify_stories
from club_news.pipeline.clusterer import cluster_stories
from club_news.pipeline.compose import compose_edition
from club_news.pipeline.context import apply_context_override, build_editorial_contexts
from club_news.pipeline.provenance import analyze_provenance
from club_news.pipeline.rank import rank_stories
from club_news.pipeline.review import add_review_action
from club_news.pipeline.scorer import score_stories
from club_news.storage.db import create_engine, create_session_factory
from club_news.storage.migrations import upgrade_to_head
from club_news.storage.models import (
    EditionModuleRecord,
    RankDecisionRecord,
    ReviewActionRecord,
    StoryClassificationRecord,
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


def _seed_pipeline(
    tmp_config_dir: Path,
    tmp_db_url: str,
    items: list[NewsItem],
) -> sessionmaker[Session]:
    upgrade_to_head(tmp_db_url)
    session_factory = create_session_factory(create_engine(tmp_db_url))
    with session_factory() as session:
        NewsItemRepository(session).upsert(items)
        session.commit()
    bundle = load_config(tmp_config_dir)
    with session_factory() as session:
        cluster_stories(session, club_id="inter", rules=bundle.clustering)
        analyze_provenance(session, club_id="inter", reporters=bundle.reporters)
        score_stories(
            session,
            club_id="inter",
            rules=bundle.scoring,
            authority_source_ids={"inter_official_news"},
        )
        session.commit()
    return session_factory


def _authority() -> set[str]:
    return {"inter_official_news"}


def test_classify_stories(tmp_config_dir: Path, tmp_db_url: str) -> None:
    """官方转会与青年队伤病得到正确类别与球队范围。"""
    session_factory = _seed_pipeline(
        tmp_config_dir,
        tmp_db_url,
        [
            _item("inter_official_news", "a", "Inter signed Player A", "Official signing done."),
            _item(
                "fcinternews",
                "b",
                "Primavera star injured in training",
                "The young midfielder suffered an injury.",
            ),
        ],
    )
    bundle = load_config(tmp_config_dir)
    with session_factory() as session:
        count = classify_stories(
            session,
            club_id="inter",
            rules=bundle.classification,
            authority_source_ids=_authority(),
        )
        session.commit()
        assert count == 2
        rows = {row.category: row for row in session.scalars(select(StoryClassificationRecord))}
        transfer = next(row for row in rows.values() if row.category == "transfer")
        assert transfer.story_id
        primavera = next(row for row in rows.values() if row.team_scope == "primavera")
        assert primavera.category == "availability"


def test_editorial_context_density_and_override(tmp_config_dir: Path, tmp_db_url: str) -> None:
    """转会 Story 密度触发 transfer_window; 人工覆盖保留且可审计。"""
    session_factory = _seed_pipeline(
        tmp_config_dir,
        tmp_db_url,
        [
            _item("fcinternews", "a", "Transfer fee agreed", "Fee agreed for target A."),
            _item("fcinternews", "b", "New signing offer", "Inter made a bid for B."),
        ],
    )
    bundle = load_config(tmp_config_dir)
    with session_factory() as session:
        classify_stories(
            session,
            club_id="inter",
            rules=bundle.classification,
            authority_source_ids=_authority(),
        )
        rows = build_editorial_contexts(
            session, club_id="inter", business_date=DATE, rules=bundle.contexts
        )
        session.commit()
        weights = {row.context_id: row.weight for row in rows}
        assert weights["transfer_window"] == 0.8

    with session_factory() as session:
        apply_context_override(
            session,
            club_id="inter",
            business_date=DATE,
            context_id="matchday",
            weight=1.0,
            operator="tester",
            reason="真实比赛日",
            rules=bundle.contexts,
        )
        rows = build_editorial_contexts(
            session, club_id="inter", business_date=DATE, rules=bundle.contexts
        )
        session.commit()
        matchday = next(row for row in rows if row.context_id == "matchday")
        assert matchday.weight == 1.0
        assert matchday.evidence["source"] == "human_override"
        assert matchday.evidence["operator"] == "tester"


def test_rank_strong_rules_breakdown_and_review(
    tmp_config_dir: Path, tmp_db_url: str, tmp_path: Path
) -> None:
    """官方转会命中 P0; 人工 hide 不参与; pin 进入最高层。"""
    session_factory = _seed_pipeline(
        tmp_config_dir,
        tmp_db_url,
        [
            _item("inter_official_news", "a", "Official transfer", "Inter confirmed signing."),
            _item(
                "fcinternews", "b", "Transfer rumour", "Fabrizio Romano reports a rumour about C."
            ),
        ],
    )
    bundle = load_config(tmp_config_dir)
    with session_factory() as session:
        classify_stories(
            session,
            club_id="inter",
            rules=bundle.classification,
            authority_source_ids=_authority(),
        )
        build_editorial_contexts(
            session, club_id="inter", business_date=DATE, rules=bundle.contexts
        )
        rank_stories(
            session,
            club_id="inter",
            business_date=DATE,
            ranking=bundle.ranking,
            editorial=bundle.editorial,
            authority_source_ids=_authority(),
        )
        session.commit()
        rows = list(session.scalars(select(RankDecisionRecord)))
        assert len(rows) == 2
        official = next(row for row in rows if row.breakdown["official"] is True)
        assert official.tier == "P0"
        assert official.module_id == "transfer_radar"
        assert official.strong_rule_hits == ["official_transfer_p0"]
        assert set(official.breakdown["factors"]) == {
            "base_importance",
            "context_match",
            "urgency",
            "freshness",
            "delta_novelty",
            "team_scope",
            "fan_interest",
            "diversity_adjustment",
        }
        assert all(row.rank_position for row in rows)

    # 人工 hide 一条后重排: 只剩一条
    with session_factory() as session:
        story_id = next(row.story_id for row in rows)
        add_review_action(
            session,
            club_id="inter",
            business_date=DATE,
            story_id=story_id,
            action="hide",
            operator="tester",
            reason="不采用",
        )
        rank_stories(
            session,
            club_id="inter",
            business_date=DATE,
            ranking=bundle.ranking,
            editorial=bundle.editorial,
            authority_source_ids=_authority(),
        )
        session.commit()
        remaining = list(session.scalars(select(RankDecisionRecord)))
        assert len(remaining) == 1
        assert remaining[0].story_id != story_id
        # 人工动作可审计
        reviews = list(session.scalars(select(ReviewActionRecord)))
        assert reviews[0].action == "hide" and reviews[0].operator == "tester"


def test_compose_uses_rank_modules_and_headline_guard(
    tmp_config_dir: Path, tmp_db_url: str, tmp_path: Path
) -> None:
    """有排序时 Edition 使用内容模块; 低可信传闻不进入头条。"""
    session_factory = _seed_pipeline(
        tmp_config_dir,
        tmp_db_url,
        [
            _item("inter_official_news", "a", "Official transfer", "Inter confirmed signing."),
            _item(
                "fcinternews",
                "b",
                "Hot transfer rumour",
                "Many outlets report a possible move.",
            ),
        ],
    )
    bundle = load_config(tmp_config_dir)
    outputs_root = tmp_path / "outputs"
    with session_factory() as session:
        # 热门传闻压到低置信度, 验证不得进入头条
        from club_news.storage.models import StoryDecisionRecord, StoryRecord

        rumor_story = session.scalar(
            select(StoryRecord).where(StoryRecord.title == "Hot transfer rumour")
        )
        assert rumor_story is not None
        rumor_decision = session.scalar(
            select(StoryDecisionRecord).where(StoryDecisionRecord.story_id == rumor_story.id)
        )
        assert rumor_decision is not None
        rumor_decision.confidence = 0.4
        session.commit()

    with session_factory() as session:
        classify_stories(
            session,
            club_id="inter",
            rules=bundle.classification,
            authority_source_ids=_authority(),
        )
        build_editorial_contexts(
            session, club_id="inter", business_date=DATE, rules=bundle.contexts
        )
        rank_stories(
            session,
            club_id="inter",
            business_date=DATE,
            ranking=bundle.ranking,
            editorial=bundle.editorial,
            authority_source_ids=_authority(),
        )
        edition = compose_edition(
            session,
            club_id="inter",
            business_date=DATE,
            outputs_root=outputs_root,
            config_hash="cfg-1",
            editorial=bundle.editorial,
        )
        session.commit()
        edition_id = edition.id

    from club_news.storage.models import EditionModuleRecord

    with session_factory() as session:
        modules = list(
            session.scalars(
                select(EditionModuleRecord).where(EditionModuleRecord.edition_id == edition_id)
            )
        )
        module_types = {module.module_type for module in modules}
        assert "headline" in module_types
        headline = next(module for module in modules if module.module_type == "headline")
        assert headline.title == "今日头条"

    payload = json.loads(
        (
            outputs_root
            / DATE
            / "inter"
            / "editions"
            / "daily-default"
            / edition_id
            / "edition.json"
        ).read_text(encoding="utf-8")
    )
    headline_items = [
        item
        for module in payload["modules"]
        if module["module_id"] == "headline"
        for item in module["items"]
    ]
    assert len(headline_items) == 1
    assert headline_items[0]["title"] == "Official transfer"
    # 头条条目不得在正文模块重复出现(去重)
    assert not any(
        item["story_id"] == headline_items[0]["story_id"]
        for module in payload["modules"]
        if module["module_id"] != "headline"
        for item in module["items"]
    )


import json  # noqa: E402  (局部导入保持可读)


def test_profile_module_capacity_shapes_edition(
    tmp_config_dir: Path, tmp_db_url: str, tmp_path: Path
) -> None:
    """Profile.module_capacity 决定内容模块保留与截断, 使 transfer-radar 真正不同。"""
    session_factory = _seed_pipeline(
        tmp_config_dir,
        tmp_db_url,
        [
            _item("inter_official_news", "a", "Official transfer", "Inter confirmed signing."),
            _item(
                "fcinternews", "b", "Transfer rumour", "Fabrizio Romano reports a rumour about C."
            ),
            _item(
                "inter_official_news",
                "c",
                "Matchday lineup",
                "Official starting xi for the matchday.",
            ),
        ],
    )
    bundle = load_config(tmp_config_dir)
    outputs_root = tmp_path / "outputs"
    with session_factory() as session:
        classify_stories(
            session,
            club_id="inter",
            rules=bundle.classification,
            authority_source_ids=_authority(),
        )
        build_editorial_contexts(
            session, club_id="inter", business_date=DATE, rules=bundle.contexts
        )
        rank_stories(
            session,
            club_id="inter",
            business_date=DATE,
            ranking=bundle.ranking,
            editorial=bundle.editorial,
            authority_source_ids=_authority(),
        )
        session.commit()

    with session_factory() as session:
        edition = compose_edition(
            session,
            club_id="inter",
            business_date=DATE,
            outputs_root=outputs_root,
            profile_id="transfer-radar",
            config_hash="cfg-1",
            editorial=bundle.editorial,
        )
        session.commit()
        edition_id = edition.id

    with session_factory() as session:
        modules = list(
            session.scalars(
                select(EditionModuleRecord).where(EditionModuleRecord.edition_id == edition_id)
            )
        )
        module_types = {module.module_type for module in modules}
        # transfer-radar 不含 match_center; 唯一转会条目升为头条后不再重复计入正文模块
        assert "headline" in module_types
        assert "match_center" not in module_types
