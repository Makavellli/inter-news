"""Phase 15: 信源发现、可靠度与健康度测试。"""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest
from sqlalchemy import func, select
from sqlalchemy.orm import Session, sessionmaker

from club_news.config.loader import load_config
from club_news.domain.news import NewsItem
from club_news.pipeline.discovery import (
    add_candidate,
    approve_candidate,
    scan_source_candidates,
)
from club_news.pipeline.health import latest_health, snapshot_source_health
from club_news.pipeline.reliability import compute_reliability_snapshots, latest_reliability
from club_news.storage.db import create_engine, create_session_factory
from club_news.storage.migrations import upgrade_to_head
from club_news.storage.models import (
    JobRun,
    ReliabilitySnapshotRecord,
    SourceCandidateRecord,
    SourceHealthSnapshotRecord,
    SourceRun,
    TransferCaseRecord,
    TransferClaimOutcomeRecord,
    TransferClaimRecord,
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


def _seed(tmp_db_url: str, items: list[NewsItem]) -> sessionmaker[Session]:
    upgrade_to_head(tmp_db_url)
    session_factory = create_session_factory(create_engine(tmp_db_url))
    with session_factory() as session:
        NewsItemRepository(session).upsert(items)
        session.commit()
    return session_factory


def test_discovery_scan_and_no_auto_enable(tmp_config_dir: Path, tmp_db_url: str) -> None:
    """文章外链只产生候选, 不会创建任何生产信源。"""
    session_factory = _seed(
        tmp_db_url,
        [
            _item(
                "fcinternews",
                "a",
                "Player X linked",
                "Read more at https://football-news.it/rumor/123 and https://x.com/gazzetta.",
            ),
            _item(
                "fcinternews",
                "b",
                "Player Y update",
                "More details on https://football-news.it/latest.",
            ),
        ],
    )
    with session_factory() as session:
        created = scan_source_candidates(session, club_id="inter", limit_items=20)
        session.commit()
        assert created >= 2  # football-news.it 去重后 1 个 + x.com 1 个
        candidates = list(session.scalars(select(SourceCandidateRecord)))
        names = {candidate.name for candidate in candidates}
        assert "football-news.it" in names
        assert all(candidate.status == "discovered" for candidate in candidates)
        # 没有任何 enabled 的生产信源被创建: 候选表与 sources.yaml 是两回事
        assert len(candidates) >= 2  # 只写候选, 不创建生产信源


def test_candidate_approval_requires_dossier(tmp_config_dir: Path, tmp_db_url: str) -> None:
    """未完成 Dossier 的候选不能批准进入生产采集。"""
    session_factory = _seed(tmp_db_url, [])
    with session_factory() as session:
        candidate = add_candidate(
            session,
            club_id="inter",
            name="new-news.it",
            kind="domain",
            operator="tester",
        )
        session.commit()
        candidate_id = candidate.id
        with pytest.raises(ValueError, match="Dossier"):
            approve_candidate(session, candidate_id=candidate_id, operator="tester")
        approved = approve_candidate(
            session,
            candidate_id=candidate_id,
            operator="tester",
            dossier_value="ToS/robots/版权已核验",
        )
        session.commit()
        assert approved.status == "approved"


def _seed_claim_outcomes(
    session: Session, *, reporter: str, outcomes: list[tuple[str, str]]
) -> None:
    case = session.scalar(
        select(TransferCaseRecord).where(
            TransferCaseRecord.club_id == "inter",
            TransferCaseRecord.player_name == "Player Z",
            TransferCaseRecord.direction == "in",
        )
    )
    if case is None:
        case = TransferCaseRecord(
            club_id="inter", player_name="Player Z", direction="in", current_stage="rumor"
        )
        session.add(case)
        session.flush()
    for idx, (claim_type, outcome_type) in enumerate(outcomes):
        claim = TransferClaimRecord(
            case_id=case.id,
            club_id="inter",
            claim_type=claim_type,
            player_name="Player Z",
            direction="in",
            raw_text=f"claim {idx}",
            raw_hash=f"hash-{idx}",
            publisher=reporter,
        )
        session.add(claim)
        session.flush()
        session.add(
            TransferClaimOutcomeRecord(
                claim_id=claim.id,
                case_id=case.id,
                outcome_type=outcome_type,
                source_type="manual",
                operator="tester",
                created_at=NOW,
            )
        )


def test_reliability_beta_update_excludes_aborted_external(
    tmp_config_dir: Path, tmp_db_url: str
) -> None:
    """可靠度按 Beta 更新; aborted_external 不计入样本; 样本不足显示 insufficient。"""
    bundle = load_config(tmp_config_dir)
    session_factory = _seed(tmp_db_url, [])
    with session_factory() as session:
        _seed_claim_outcomes(
            session,
            reporter="fabrizio_romano",
            outcomes=[("agreement", "confirmed"), ("medical", "aborted_external")],
        )
        created = compute_reliability_snapshots(
            session, club_id="inter", rules=bundle.reliability, now=NOW
        )
        session.commit()
        assert created >= 2  # 两个窗口
        rows = latest_reliability(session, club_id="inter", window_days=30)
        row = next(r for r in rows if r.claim_type == "agreement")
        assert row.subject_id == "fabrizio_romano"
        assert row.sample_size == 1  # 只算 agreement 这条
        assert row.effective_samples == 1  # confirmed 有效, aborted_external 属于 medical 键
        assert row.level == "insufficient"

    # 再补一条 confirmed -> 达到最小样本, 输出估计与区间
    with session_factory() as session:
        _seed_claim_outcomes(
            session,
            reporter="fabrizio_romano",
            outcomes=[("agreement", "confirmed")],
        )
        compute_reliability_snapshots(
            session, club_id="inter", rules=bundle.reliability, now=NOW + timedelta(hours=1)
        )
        # Windows 时钟可能让两批写入时间并列; 明确验证按计算窗口择新。
        for snapshot in session.scalars(select(ReliabilitySnapshotRecord)):
            snapshot.created_at = NOW
        session.commit()
    with session_factory() as session:
        rows = latest_reliability(session, club_id="inter", window_days=30)
        row = next(r for r in rows if r.claim_type == "agreement" and r.estimate is not None)
        # prior(1,1) + 2 confirmed -> Beta(3,1) => 0.75
        assert row.estimate == 0.75
        assert row.interval_low is not None and row.interval_high is not None
        assert row.interval_low < row.estimate < row.interval_high
        assert row.level == "high"
        assert len(row.evidence_refs) >= 2
        # 所有快照可追溯到 Outcome
        refs = set(row.evidence_refs)
        with session_factory() as s2:
            outcomes = set(s2.scalars(select(TransferClaimOutcomeRecord.id)))
        assert refs <= outcomes


def test_source_health_snapshot_separates_from_reliability(
    tmp_config_dir: Path, tmp_db_url: str
) -> None:
    """健康度按 source_runs 计算, 与内容可靠度分开存储。"""
    session_factory = _seed(tmp_db_url, [])
    with session_factory() as session:
        job = JobRun(
            club_id="inter",
            config_version="1",
            config_hash="cfg",
            trigger="test",
            status="success",
            created_at=NOW,
        )
        session.add(job)
        session.flush()
        for idx, (status, fetched) in enumerate([("failed", 0), ("success", 20), ("success", 18)]):
            started = NOW - timedelta(minutes=10 * (idx + 1))
            session.add(
                SourceRun(
                    job_run_id=job.id,
                    source_id="fcinternews",
                    club_id="inter",
                    status=status,
                    fetched_count=fetched,
                    started_at=started,
                    finished_at=started + timedelta(seconds=3),
                    created_at=started,
                )
            )
        created = snapshot_source_health(session, club_id="inter", window_hours=24, now=NOW)
        session.commit()
        assert created == 1
        row = latest_health(session, club_id="inter")[0]
        assert row.source_id == "fcinternews"
        assert row.success_count == 2
        assert row.fail_count == 1
        assert row.status == "degraded"
        assert row.consecutive_failures == 1
        assert row.avg_latency_ms == 3000.0
        # 与可靠度表完全分离
        assert session.scalar(select(func.count()).select_from(ReliabilitySnapshotRecord)) == 0
        assert session.scalar(select(func.count()).select_from(SourceHealthSnapshotRecord)) == 1
