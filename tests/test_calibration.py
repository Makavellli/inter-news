"""calibrate: 信号采集(确定性)与 LLM 提案(校验/不自动应用)的离线测试。"""

from __future__ import annotations

from datetime import UTC, datetime
from pathlib import Path

from sqlalchemy import create_engine, select
from sqlalchemy.orm import Session, sessionmaker

from club_news.calibration import (
    MockCalibrationProposer,
    build_calibration_prompt,
    build_calibration_proposer,
    collect_calibration_signals,
    validate_proposal,
)
from club_news.config.loader import load_config
from club_news.domain.news import NewsItem
from club_news.storage.migrations import upgrade_to_head
from club_news.storage.models import (
    NewsItemRecord,
    ReviewActionRecord,
    StoryClassificationRecord,
    StoryDecisionRecord,
    StoryMemberRecord,
    StoryRecord,
    utcnow,
)
from club_news.storage.repository import NewsItemRepository

NOW = datetime.now(UTC)
DATE = "2026-08-11"


def _seed(session_factory: sessionmaker[Session]) -> None:
    with session_factory() as session:
        item = NewsItem(
            club_id="inter",
            source_id="fcinternews",
            source_name="fcinternews",
            source_type="rss",
            title='Guti: "Dumfries is a constant threat"',
            url="https://example.com/guti",
            canonical_url="https://example.com/guti",
            external_id="guti",
            content="An interview about Dumfries and the match.",
            published_at=NOW,
            collected_at=NOW,
        )
        NewsItemRepository(session).upsert([item])
        item_record = session.scalar(
            select(NewsItemRecord).where(NewsItemRecord.external_id == "guti")
        )
        assert item_record is not None
        story = StoryRecord(
            club_id="inter",
            title='Guti: "Dumfries is a constant threat"',
            status="new",
            first_seen_at=NOW,
            last_seen_at=NOW,
            data={"source_ids": ["fcinternews"]},
        )
        session.add(story)
        session.flush()
        session.add(
            StoryMemberRecord(
                story_id=story.id, news_item_id=item_record.id, role="source", added_at=utcnow()
            )
        )
        session.add(
            StoryClassificationRecord(
                story_id=story.id,
                club_id="inter",
                category="press",
                team_scope="first_team",
                topics=["quoted_statement"],
                method="rule",
                rules_version="1",
                confidence=1.0,
                evidence={},
            )
        )
        session.add(
            StoryDecisionRecord(
                story_id=story.id,
                club_id="inter",
                confidence=0.25,
                importance=50.0,
                publish_level="hold",
                rules_version="1",
                qualifier=False,
                explanation={},
                decided_at=utcnow(),
            )
        )
        session.add(
            ReviewActionRecord(
                club_id="inter",
                business_date=DATE,
                story_id=story.id,
                action="demote",
                reason="排序过高",
                operator="tester",
            )
        )
        session.commit()


def test_collect_calibration_signals(tmp_config_dir: Path, tmp_db_url: str) -> None:
    upgrade_to_head(tmp_db_url)
    session_factory = sessionmaker(bind=create_engine(tmp_db_url), expire_on_commit=False)
    _seed(session_factory)
    with session_factory() as session:
        signals = collect_calibration_signals(
            session, club_id="inter", business_date=DATE, lookback_days=14
        )
    assert signals["club_id"] == "inter"
    assert len(signals["review_disagreements"]) == 1
    disagreement = signals["review_disagreements"][0]
    assert disagreement["action"] == "demote"
    assert disagreement["rule_category"] == "press"
    # 名宿/媒体言论被记录(当前为 HOLD, 待完善来源画像)
    assert len(signals["held_commentary"]) == 1
    assert signals["held_commentary"][0]["category"] == "press"


def test_validate_proposal_bounds_and_unknown(tmp_config_dir: Path) -> None:
    bundle = load_config(tmp_config_dir)
    clean, warnings = validate_proposal(
        {
            "classification": {
                "transfer": {
                    "add_keywords": ["loan bid", "Loan Bid"],
                    "remove_keywords": ["contract"],
                },
                "nope": {"add_keywords": ["x"]},
            },
            "ranking_weights": {
                "base_importance": 0.3,
                "context_match": 1.5,
                "bogus": 0.5,
            },
            "reasoning": ["r1", 3],
        },
        bundle,
    )
    assert clean["classification"]["transfer"]["add_keywords"] == ["loan bid"]
    assert clean["classification"]["transfer"]["remove_keywords"] == ["contract"]
    assert "nope" not in clean["classification"]
    assert clean["ranking_weights"]["base_importance"] == 0.3
    assert "context_match" not in clean["ranking_weights"]
    assert "bogus" not in clean["ranking_weights"]
    assert "r1" in clean["reasoning"]
    assert any("未知分类" in warning for warning in warnings)
    assert any("超出 0~1" in warning for warning in warnings)


def test_mock_proposer_and_factory(tmp_config_dir: Path) -> None:
    bundle = load_config(tmp_config_dir)
    proposer = build_calibration_proposer(bundle.ai)
    assert isinstance(proposer, MockCalibrationProposer)
    result = proposer.propose({"a": 1}, bundle)
    assert result["applied"] is False
    assert result["proposal"]["classification"] == {}
    assert result["proposal"]["ranking_weights"] == {}


def test_build_calibration_prompt_includes_rules(tmp_config_dir: Path) -> None:
    bundle = load_config(tmp_config_dir)
    prompt = build_calibration_prompt({"review_disagreements": []}, bundle)
    assert "ranking_weights" in prompt
    assert "classification_categories" in prompt
    assert "transfer" in prompt
