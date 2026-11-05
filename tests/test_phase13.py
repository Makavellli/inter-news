"""Phase 13: 分类/Context/排序/人工编辑测试。"""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest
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
    EditionItemRecord,
    EditionModuleRecord,
    EditionRunRecord,
    RankDecisionRecord,
    ReviewActionRecord,
    StoryClassificationRecord,
    StoryDecisionRecord,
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


def test_latest_review_and_reset_preserve_audit(tmp_config_dir: Path, tmp_db_url: str) -> None:
    """重复纠偏取最新值; reset 恢复自动且不删除事实或人工历史。"""
    factory = _seed_pipeline(
        tmp_config_dir,
        tmp_db_url,
        [_item("inter_official_news", "a", "Official transfer", "Inter confirmed signing.")],
    )
    bundle = load_config(tmp_config_dir)
    with factory() as session:
        classify_stories(
            session, club_id="inter", rules=bundle.classification, authority_source_ids=_authority()
        )
        decision = session.scalar(select(StoryDecisionRecord))
        assert decision is not None
        story_id = decision.story_id
        fact_scores = (decision.confidence, decision.importance, decision.publish_level)

        def rerank() -> RankDecisionRecord | None:
            rank_stories(
                session,
                club_id="inter",
                business_date=DATE,
                ranking=bundle.ranking,
                editorial=bundle.editorial,
                authority_source_ids=_authority(),
            )
            return session.scalar(select(RankDecisionRecord))

        def review(action: str, sequence: int, module: str | None = None) -> None:
            row = add_review_action(
                session,
                club_id="inter",
                business_date=DATE,
                story_id=story_id,
                action=action,
                module_id=module,
                operator="tester",
                reason="人工纠偏回归",
            )
            row.created_at = NOW + timedelta(seconds=sequence)
            session.flush()

        review("pin", 1)
        review("demote", 2)
        row = rerank()
        assert row is not None and row.tier == "P1"
        review("change_module", 3, "availability")
        review("change_module", 4, "player_life")
        row = rerank()
        assert row is not None and row.module_id == "player_life"
        review("hide", 5)
        assert rerank() is None
        review("reset", 6)
        row = rerank()
        assert row is not None and (row.tier, row.module_id) == ("P0", "transfer_radar")
        review("demote", 7)
        row = rerank()
        assert row is not None and row.tier == "P1"
        assert len(list(session.scalars(select(ReviewActionRecord)))) == 7
        assert (decision.confidence, decision.importance, decision.publish_level) == fact_scores


def test_reviews_respect_business_date_and_expiry(tmp_config_dir: Path, tmp_db_url: str) -> None:
    factory = _seed_pipeline(
        tmp_config_dir,
        tmp_db_url,
        [_item("inter_official_news", "a", "Official transfer", "Inter confirmed signing.")],
    )
    bundle = load_config(tmp_config_dir)
    with factory() as session:
        classify_stories(
            session, club_id="inter", rules=bundle.classification, authority_source_ids=_authority()
        )
        decision = session.scalar(select(StoryDecisionRecord))
        assert decision is not None
        for date, expires in [("2026-08-12", None), (DATE, NOW - timedelta(days=1))]:
            add_review_action(
                session,
                club_id="inter",
                business_date=date,
                story_id=decision.story_id,
                action="hide",
                operator="tester",
                expires_at=expires,
            )
        rank_stories(
            session,
            club_id="inter",
            business_date=DATE,
            ranking=bundle.ranking,
            editorial=bundle.editorial,
            authority_source_ids=_authority(),
        )
        row = session.scalar(select(RankDecisionRecord))
        assert row is not None and row.tier == "P0"


@pytest.mark.parametrize(
    "action,tier,expected",
    [
        ("boost", "P0", "P0"),
        ("boost", "P3", "P2"),
        ("boost", "HOLD", "HOLD"),
        ("pin", "HOLD", "HOLD"),
        ("demote", "HOLD", "HOLD"),
    ],
)
def test_review_priority_preserves_hold(action: str, tier: str, expected: str) -> None:
    from club_news.pipeline.rank import _review_tier

    review = ReviewActionRecord(story_id="story", action=action)
    assert _review_tier([review], "story", tier, ["P0", "P1", "P2", "P3", "HOLD"]) == expected


def test_review_edition_reuses_snapshot_and_keeps_original(
    tmp_config_dir: Path, tmp_db_url: str, tmp_path: Path
) -> None:
    """人工版固定输入, 应用新排序且保留原 Edition 与其条目。"""
    factory = _seed_pipeline(
        tmp_config_dir,
        tmp_db_url,
        [
            _item("inter_official_news", "a", "Official transfer", "Inter confirmed signing."),
            _item(
                "inter_official_news",
                "b",
                "Matchday lineup",
                "Official starting xi for the matchday.",
            ),
        ],
    )
    bundle = load_config(tmp_config_dir)
    with factory() as session:
        classify_stories(
            session, club_id="inter", rules=bundle.classification, authority_source_ids=_authority()
        )
        rank_stories(
            session,
            club_id="inter",
            business_date=DATE,
            ranking=bundle.ranking,
            editorial=bundle.editorial,
            authority_source_ids=_authority(),
        )
        original = compose_edition(
            session,
            club_id="inter",
            business_date=DATE,
            outputs_root=tmp_path,
            config_hash="cfg-1",
            editorial=bundle.editorial,
        )
        original_id = original.id
        snapshot_id = original.input_snapshot_id
        rank = session.scalar(
            select(RankDecisionRecord).where(RankDecisionRecord.module_id == "transfer_radar")
        )
        assert rank is not None
        add_review_action(
            session,
            club_id="inter",
            business_date=DATE,
            story_id=rank.story_id,
            action="hide",
            operator="tester",
        )
        rank_stories(
            session,
            club_id="inter",
            business_date=DATE,
            ranking=bundle.ranking,
            editorial=bundle.editorial,
            authority_source_ids=_authority(),
        )
        revised = compose_edition(
            session,
            club_id="inter",
            business_date=DATE,
            outputs_root=tmp_path,
            config_hash="cfg-1",
            editorial=bundle.editorial,
            profile_version="review-test",
            input_snapshot_id=snapshot_id,
        )
        assert revised.id != original_id
        assert revised.input_snapshot_id == snapshot_id
        assert session.get(EditionRunRecord, original_id) is not None

        def item_count(edition_id: str) -> int:
            return len(
                list(
                    session.scalars(
                        select(EditionItemRecord)
                        .join(EditionModuleRecord)
                        .where(EditionModuleRecord.edition_id == edition_id)
                    )
                )
            )

        assert item_count(original_id) == 2
        assert item_count(revised.id) == 1
