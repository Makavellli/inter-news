"""Phase 14: 转会 Claim 账本、Outcome 与概率快照测试。"""

from __future__ import annotations

from datetime import UTC, datetime
from pathlib import Path

from sqlalchemy import func, select
from sqlalchemy.orm import Session, sessionmaker

from club_news.config.loader import load_config
from club_news.domain.news import NewsItem
from club_news.pipeline.classify import classify_stories
from club_news.pipeline.clusterer import cluster_stories
from club_news.pipeline.provenance import analyze_provenance
from club_news.pipeline.scorer import score_stories
from club_news.pipeline.transfer import (
    compute_probability,
    extract_transfer_claims,
    record_outcome,
)
from club_news.storage.db import create_engine, create_session_factory
from club_news.storage.migrations import upgrade_to_head
from club_news.storage.models import (
    TransferCaseRecord,
    TransferClaimOutcomeRecord,
    TransferClaimRecord,
    TransferProbabilitySnapshotRecord,
)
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
        classify_stories(
            session,
            club_id="inter",
            rules=bundle.classification,
            authority_source_ids={"inter_official_news"},
        )
        session.commit()
    return session_factory


def test_four_republished_items_form_one_claim_origin(
    tmp_config_dir: Path, tmp_db_url: str
) -> None:
    """四篇转载同一记者的消息只形成一个独立 Claim origin。"""
    session_factory = _seed_pipeline(
        tmp_config_dir,
        tmp_db_url,
        [
            _item(
                "fcinternews",
                "r1",
                "Inter agree fee for Player X",
                "According to Fabrizio Romano, Inter agreed the fee.",
            ),
            _item(
                "fcinternews",
                "r2",
                "Inter agree fee for Player X",
                "Romano says Inter agreed the fee for X.",
            ),
            _item(
                "fcinternews",
                "r3",
                "Inter agree fee for Player X",
                "Fabrizio Romano reports Inter agreement for Player X.",
            ),
            _item(
                "fcinternews",
                "r4",
                "Inter agree fee for Player X",
                "Romano: fee agreed for Player X with Inter.",
            ),
        ],
    )
    bundle = load_config(tmp_config_dir)
    with session_factory() as session:
        created = extract_transfer_claims(
            session, club_id="inter", business_date="2026-08-11", rules=bundle.transfers
        )
        session.commit()
        assert created == 4
        claims = list(session.scalars(select(TransferClaimRecord)))
        assert len(claims) == 4
        origins = [claim for claim in claims if not claim.is_duplicate]
        assert len(origins) == 1
        duplicates = [claim for claim in claims if claim.is_duplicate]
        assert all(claim.origin_claim_id == origins[0].id for claim in duplicates)

        case = session.scalar(select(TransferCaseRecord))
        assert case is not None
        assert case.player_name == "Player X"
        assert case.current_stage == "agreement"
        snapshot = compute_probability(session, case_id=case.id, rules=bundle.transfers)
        session.commit()
        assert snapshot.feature_breakdown["independent_origins"] == 1
        assert snapshot.feature_breakdown["origin_boost"] == 0.0


def test_aborted_external_does_not_penalize_claim(tmp_config_dir: Path, tmp_db_url: str) -> None:
    """体检 Claim 正确但交易外因中止: 不按负面消息处罚。"""
    session_factory = _seed_pipeline(
        tmp_config_dir,
        tmp_db_url,
        [
            _item(
                "fcinternews",
                "m1",
                "Player X undergoes medical",
                "Player X has a medical at Inter today for the transfer.",
            ),
        ],
    )
    bundle = load_config(tmp_config_dir)
    with session_factory() as session:
        extract_transfer_claims(
            session, club_id="inter", business_date="2026-08-11", rules=bundle.transfers
        )
        case = session.scalar(select(TransferCaseRecord))
        assert case is not None
        claim = session.scalar(select(TransferClaimRecord))
        assert claim is not None
        record_outcome(
            session,
            claim_id=claim.id,
            outcome_type="aborted_external",
            operator="tester",
            reason="体检失败",
        )
        snapshot = compute_probability(session, case_id=case.id, rules=bundle.transfers)
        session.commit()
        # 外因中止: Case 概率按 aborted_external 基准, 且不被记为负面/伪造错误
        assert snapshot.probability == 0.05
        assert snapshot.feature_breakdown["conflict_penalty"] == 0.0
        assert snapshot.feature_breakdown["negative_outcomes"] == []
        assert snapshot.feature_breakdown["has_aborted_external"] is True
        assert case.current_stage == "aborted_external"
        # 人工核验记录可追溯
        outcome = session.scalar(select(TransferClaimOutcomeRecord))
        assert outcome is not None
        assert outcome.outcome_type == "aborted_external"
        assert outcome.operator == "tester"


def test_negative_outcome_reduces_probability(tmp_config_dir: Path, tmp_db_url: str) -> None:
    """负面核验(refuted)降低概率, 但无法核验的 Claim 不被自动判错。"""
    session_factory = _seed_pipeline(
        tmp_config_dir,
        tmp_db_url,
        [
            _item(
                "fcinternews",
                "n1",
                "Inter interested in Player Z",
                "Inter are keen on a transfer for Player Z per Romano.",
            ),
        ],
    )
    bundle = load_config(tmp_config_dir)
    with session_factory() as session:
        extract_transfer_claims(
            session, club_id="inter", business_date="2026-08-11", rules=bundle.transfers
        )
        case = session.scalar(select(TransferCaseRecord))
        claim = session.scalar(select(TransferClaimRecord))
        assert case is not None and claim is not None
        # 未核验: 不自动计错
        untouched = compute_probability(session, case_id=case.id, rules=bundle.transfers)
        assert untouched.feature_breakdown["conflict_penalty"] == 0.0
        # 人工核验为负面
        record_outcome(session, claim_id=claim.id, outcome_type="refuted", operator="tester")
        penalized = compute_probability(session, case_id=case.id, rules=bundle.transfers)
        session.commit()
        assert penalized.probability == max(0.02, 0.15 - 0.2)
        assert penalized.feature_breakdown["negative_outcomes"] == ["refuted"]


def test_probability_snapshots_are_replayable(tmp_config_dir: Path, tmp_db_url: str) -> None:
    """相同输入重算得到相同概率; 状态变化追加新快照并保留解释。"""
    session_factory = _seed_pipeline(
        tmp_config_dir,
        tmp_db_url,
        [
            _item(
                "fcinternews",
                "a1",
                "Inter make bid for Player W",
                "Inter submitted an offer for Player W in a transfer deal.",
            ),
            _item(
                "fcinternews",
                "a2",
                "Inter make bid for Player W",
                "Inter submitted an offer for Player W in a transfer deal (Gazzetta).",
            ),
        ],
    )
    bundle = load_config(tmp_config_dir)
    with session_factory() as session:
        extract_transfer_claims(
            session, club_id="inter", business_date="2026-08-11", rules=bundle.transfers
        )
        case = session.scalar(select(TransferCaseRecord))
        assert case is not None
        assert case.current_stage == "bid"
        first = compute_probability(session, case_id=case.id, rules=bundle.transfers)
        second = compute_probability(session, case_id=case.id, rules=bundle.transfers)
        session.commit()
        assert first.probability == second.probability
        assert first.feature_breakdown == second.feature_breakdown
        # 状态变化: 官方确认后追加新快照且概率=1
        from club_news.storage.repository import NewsItemRepository

    with session_factory() as session:
        NewsItemRepository(session).upsert(
            [
                _item(
                    "inter_official_news",
                    "off",
                    "Inter confirm signing of Player W",
                    "Inter officially announced the signing of Player W.",
                )
            ]
        )
        session.commit()
    with session_factory() as session:
        bundle2 = load_config(tmp_config_dir)
        cluster_stories(session, club_id="inter", rules=bundle2.clustering)
        analyze_provenance(session, club_id="inter", reporters=bundle2.reporters)
        score_stories(
            session,
            club_id="inter",
            rules=bundle2.scoring,
            authority_source_ids={"inter_official_news"},
        )
        classify_stories(
            session,
            club_id="inter",
            rules=bundle2.classification,
            authority_source_ids={"inter_official_news"},
        )
        extract_transfer_claims(
            session, club_id="inter", business_date="2026-08-11", rules=bundle2.transfers
        )
        case = session.scalar(
            select(TransferCaseRecord).where(TransferCaseRecord.player_name == "Player W")
        )
        assert case is not None
        final = compute_probability(session, case_id=case.id, rules=bundle2.transfers)
        session.commit()
        assert final.level == "official"
        assert final.probability == 1.0
        assert final.interval_low == final.interval_high == 1.0
        count = session.scalar(select(func.count()).select_from(TransferProbabilitySnapshotRecord))
        assert count == 3
        assert case.status == "closed"


def test_unverified_claim_not_counted_as_error(tmp_config_dir: Path, tmp_db_url: str) -> None:
    """无 Outcome 的 Claim 不进入负面惩罚, 也不产生误判记录。"""
    session_factory = _seed_pipeline(
        tmp_config_dir,
        tmp_db_url,
        [
            _item(
                "fcinternews",
                "u1",
                "Inter keen on Player V",
                "Inter are monitoring a transfer for Player V.",
            ),
        ],
    )
    bundle = load_config(tmp_config_dir)
    with session_factory() as session:
        extract_transfer_claims(
            session, club_id="inter", business_date="2026-08-11", rules=bundle.transfers
        )
        case = session.scalar(select(TransferCaseRecord))
        assert case is not None
        snapshot = compute_probability(session, case_id=case.id, rules=bundle.transfers)
        session.commit()
        outcomes = session.scalar(select(func.count()).select_from(TransferClaimOutcomeRecord))
        assert outcomes == 0
        assert snapshot.feature_breakdown["conflict_penalty"] == 0.0
        assert snapshot.level == "low"
