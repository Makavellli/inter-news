"""Runner orchestration, locks and cards tests."""

from __future__ import annotations

import json
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest
from sqlalchemy import func, select
from sqlalchemy.orm import Session, sessionmaker

from club_news.config.loader import load_config
from club_news.config.models import ConfigBundle, SourceConfig, WechatConfig
from club_news.domain.news import NewsItem
from club_news.jobs.locker import acquire_lock, heartbeat_lock, release_lock
from club_news.jobs.runner import STAGES, run_pipeline
from club_news.sources.base import CollectionResult, RetrievedArtifact, SourceAdapter, SourceError
from club_news.sources.http import HttpClient, body_hash, utcnow
from club_news.sources.registry import SourceRegistry
from club_news.storage.db import create_engine, create_session_factory
from club_news.storage.migrations import upgrade_to_head
from club_news.storage.models import (
    JobLockRecord,
    JobRun,
    JobStatus,
    PublicationRecord,
    SourceRun,
    SourceStatus,
)

NOW = datetime.now(UTC)
REPORT_DATE = "2026-08-10"


class FakeAdapter(SourceAdapter):
    source_type = "fake"

    def __init__(self, source_id: str) -> None:
        self._source_id = source_id

    def supports(self, source: SourceConfig) -> bool:
        return source.id == self._source_id

    async def collect(
        self, source: SourceConfig, since: datetime, http: HttpClient
    ) -> CollectionResult:
        item = NewsItem(
            club_id="inter",
            source_id=source.id,
            source_name=source.name,
            source_type=source.type,
            title=f"Story from {self._source_id}",
            url=f"https://example.com/{self._source_id}",
            canonical_url=f"https://example.com/{self._source_id}",
            external_id=f"{self._source_id}-1",
            content="Official: Inter completed the signing for Player A.",
            published_at=NOW,
            collected_at=NOW,
        )
        artifact = RetrievedArtifact(
            url=item.url,
            status_code=200,
            content_type="text/html",
            headers={},
            body_hash=body_hash("body"),
            body_preview="body",
            body_size=4,
            fetched_at=utcnow(),
        )
        return CollectionResult(items=[item], artifacts=[artifact])


def _prepare(
    tmp_config_dir: Path,
    tmp_db_url: str,
) -> tuple[ConfigBundle, sessionmaker[Session], SourceRegistry]:
    upgrade_to_head(tmp_db_url)
    bundle = load_config(tmp_config_dir)
    session_factory = create_session_factory(create_engine(tmp_db_url))
    registry = SourceRegistry(
        [
            FakeAdapter("inter_official_news"),
            FakeAdapter("fcinternews"),
        ]
    )
    return bundle, session_factory, registry


class FailingAdapter(SourceAdapter):
    source_type = "fake"

    def __init__(self, source_id: str) -> None:
        self._source_id = source_id

    def supports(self, source: SourceConfig) -> bool:
        return source.id == self._source_id

    async def collect(
        self, source: SourceConfig, since: datetime, http: HttpClient
    ) -> CollectionResult:
        raise SourceError(f"{source.id} 采集失败(测试)")


def test_run_pipeline_end_to_end(tmp_config_dir: Path, tmp_db_url: str, tmp_path: Path) -> None:
    bundle, session_factory, registry = _prepare(tmp_config_dir, tmp_db_url)

    result = run_pipeline(
        bundle=bundle,
        club_id="inter",
        since=NOW - timedelta(hours=12),
        report_date=REPORT_DATE,
        session_factory=session_factory,
        outputs_root=tmp_path / "outputs",
        registry=registry,
        http=HttpClient(max_retries=0),
    )

    assert result.status == JobStatus.SUCCESS
    assert [outcome.name for outcome in result.stages] == STAGES
    assert all(outcome.ok for outcome in result.stages)
    assert result.execution_report.is_file()

    payload = json.loads(result.execution_report.read_text(encoding="utf-8"))
    assert payload["status"] == "success"

    cards_dir = tmp_path / "outputs" / REPORT_DATE / "inter" / "cards"
    card_files = list(cards_dir.glob("*.html"))
    assert card_files, "expected at least one headline card"

    with session_factory() as session:
        assert session.scalar(select(func.count()).select_from(JobLockRecord)) == 0

    with session_factory() as session:
        job = session.get(JobRun, result.job_run_id)
        assert job is not None
        assert job.status == JobStatus.SUCCESS.value


def test_resume_from_cards(tmp_config_dir: Path, tmp_db_url: str, tmp_path: Path) -> None:
    bundle, session_factory, registry = _prepare(tmp_config_dir, tmp_db_url)
    run_pipeline(
        bundle=bundle,
        club_id="inter",
        since=NOW - timedelta(hours=12),
        report_date=REPORT_DATE,
        session_factory=session_factory,
        outputs_root=tmp_path / "outputs",
        registry=registry,
        http=HttpClient(max_retries=0),
    )

    resumed = run_pipeline(
        bundle=bundle,
        club_id="inter",
        since=NOW - timedelta(hours=12),
        report_date=REPORT_DATE,
        session_factory=session_factory,
        outputs_root=tmp_path / "outputs",
        resume_from="cards",
        registry=registry,
        http=HttpClient(max_retries=0),
    )

    assert resumed.status == JobStatus.SUCCESS
    assert [outcome.name for outcome in resumed.stages] == ["cards", "wechat"]


def test_lock_acquire_release_and_expiry(tmp_config_dir: Path, tmp_db_url: str) -> None:
    upgrade_to_head(tmp_db_url)
    session_factory = create_session_factory(create_engine(tmp_db_url))

    with session_factory() as session:
        assert acquire_lock(session, lock_key="k", run_id="r1") is True
        assert acquire_lock(session, lock_key="k", run_id="r2") is False
        assert heartbeat_lock(session, lock_key="k") is True
        assert release_lock(session, lock_key="k") is True
        assert release_lock(session, lock_key="k") is False
        session.commit()

    with session_factory() as session:
        assert acquire_lock(session, lock_key="k", run_id="r3") is True
        lock = session.scalar(select(JobLockRecord))
        assert lock is not None
        lock.expires_at = utcnow() - timedelta(seconds=1)
        session.flush()
        assert acquire_lock(session, lock_key="k", run_id="r4") is True
        session.commit()


def test_run_pipeline_stops_when_all_sources_fail(
    tmp_config_dir: Path, tmp_db_url: str, tmp_path: Path
) -> None:
    """全部信源采集失败: 流水线在 collect 后终止, Job 记 FAILED, 不产出发布物。"""
    upgrade_to_head(tmp_db_url)
    bundle = load_config(tmp_config_dir)
    session_factory = create_session_factory(create_engine(tmp_db_url))
    registry = SourceRegistry(
        [
            FailingAdapter("inter_official_news"),
            FailingAdapter("fcinternews"),
        ]
    )

    result = run_pipeline(
        bundle=bundle,
        club_id="inter",
        since=NOW - timedelta(hours=12),
        report_date=REPORT_DATE,
        session_factory=session_factory,
        outputs_root=tmp_path / "outputs",
        registry=registry,
        http=HttpClient(max_retries=0),
    )

    assert result.status == JobStatus.FAILED
    assert [outcome.name for outcome in result.stages] == ["collect"]
    collect_outcome = result.stages[0]
    assert collect_outcome.ok is False
    assert collect_outcome.error is not None
    assert "全部 2 个信源采集失败" in collect_outcome.error

    with session_factory() as session:
        job = session.get(JobRun, result.job_run_id)
        assert job is not None
        assert job.status == JobStatus.FAILED.value
        failed_runs = list(
            session.scalars(select(SourceRun).where(SourceRun.job_run_id == result.job_run_id))
        )
        assert {run.status for run in failed_runs} == {SourceStatus.FAILED.value}


def test_run_pipeline_partial_source_failure_degrades_and_skips_wechat_push(
    tmp_config_dir: Path,
    tmp_db_url: str,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """部分信源失败: Job 记 PARTIAL_SUCCESS, wechat 自动推送因数据不完整而降级跳过。"""
    upgrade_to_head(tmp_db_url)
    bundle = load_config(tmp_config_dir).model_copy(update={"wechat": WechatConfig(auto_push=True)})
    session_factory = create_session_factory(create_engine(tmp_db_url))
    registry = SourceRegistry(
        [
            FakeAdapter("inter_official_news"),
            FailingAdapter("fcinternews"),
        ]
    )
    # 配置密钥以越过"未配置静默跳过"分支, 验证失败信源触发的发布降级
    monkeypatch.setenv("WECHAT_APP_ID", "test-app")
    monkeypatch.setenv("WECHAT_APP_SECRET", "test-secret")

    result = run_pipeline(
        bundle=bundle,
        club_id="inter",
        since=NOW - timedelta(hours=12),
        report_date=REPORT_DATE,
        session_factory=session_factory,
        outputs_root=tmp_path / "outputs",
        registry=registry,
        http=HttpClient(max_retries=0),
    )

    assert result.status == JobStatus.PARTIAL_SUCCESS
    outcomes = {outcome.name: outcome for outcome in result.stages}
    assert [name for name in outcomes] == STAGES
    collect_outcome = outcomes["collect"]
    assert collect_outcome.ok is True
    assert collect_outcome.degraded is True
    assert collect_outcome.degraded_reason is not None
    assert "1/2 个信源采集失败" in collect_outcome.degraded_reason
    wechat_outcome = outcomes["wechat"]
    assert wechat_outcome.ok is True
    assert wechat_outcome.degraded is True
    assert wechat_outcome.degraded_reason is not None
    assert "跳过公众号自动推送" in wechat_outcome.degraded_reason
    assert "fcinternews" in wechat_outcome.degraded_reason

    with session_factory() as session:
        job = session.get(JobRun, result.job_run_id)
        assert job is not None
        assert job.status == JobStatus.PARTIAL_SUCCESS.value
        assert session.scalar(select(func.count()).select_from(PublicationRecord)) == 0


def test_run_pipeline_wechat_skips_silently_without_credentials(
    tmp_config_dir: Path,
    tmp_db_url: str,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """auto_push 开启但未配置密钥: wechat 节点静默跳过, 不降级也不失败(ADR-0018)。"""
    upgrade_to_head(tmp_db_url)
    bundle = load_config(tmp_config_dir).model_copy(update={"wechat": WechatConfig(auto_push=True)})
    session_factory = create_session_factory(create_engine(tmp_db_url))
    monkeypatch.delenv("WECHAT_APP_ID", raising=False)
    monkeypatch.delenv("WECHAT_APP_SECRET", raising=False)

    result = run_pipeline(
        bundle=bundle,
        club_id="inter",
        since=NOW - timedelta(hours=12),
        report_date=REPORT_DATE,
        session_factory=session_factory,
        outputs_root=tmp_path / "outputs",
        registry=SourceRegistry([FakeAdapter("inter_official_news"), FakeAdapter("fcinternews")]),
        http=HttpClient(max_retries=0),
    )

    assert result.status == JobStatus.SUCCESS
    wechat_outcome = next(o for o in result.stages if o.name == "wechat")
    assert wechat_outcome.ok is True
    assert wechat_outcome.degraded is False
