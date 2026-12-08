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
    StageRun,
    StageStatus,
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


def test_dry_run_isolates_outputs_and_never_calls_wechat(
    tmp_config_dir: Path,
    tmp_db_url: str,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    bundle, session_factory, registry = _prepare(tmp_config_dir, tmp_db_url)
    bundle.wechat = WechatConfig(auto_push=True)
    monkeypatch.setenv("WECHAT_APP_ID", "app")
    monkeypatch.setenv("WECHAT_APP_SECRET", "secret")

    def forbidden_push(*args: object, **kwargs: object) -> None:
        pytest.fail("dry-run must not create a WeChat client or push")

    monkeypatch.setattr("club_news.jobs.runner.WechatClient", forbidden_push)
    monkeypatch.setattr("club_news.jobs.runner.push_edition_draft", forbidden_push)
    outputs = tmp_path / "outputs"
    normal = outputs / REPORT_DATE / "inter" / "progress.json"
    normal.parent.mkdir(parents=True)
    normal.write_text("original", encoding="utf-8")
    with session_factory() as session:
        acquire_lock(session, lock_key=f"run:inter:{REPORT_DATE}", run_id="older-run")
        old_lock = session.scalar(select(JobLockRecord))
        assert old_lock is not None
        old_lock.expires_at = utcnow() - timedelta(seconds=1)
        session.commit()
    result = run_pipeline(
        bundle=bundle,
        club_id="inter",
        since=NOW - timedelta(hours=12),
        report_date=REPORT_DATE,
        session_factory=session_factory,
        outputs_root=outputs,
        registry=registry,
        http=HttpClient(max_retries=0),
        dry_run=True,
    )
    assert result.status == JobStatus.SUCCESS
    assert normal.read_text(encoding="utf-8") == "original"
    assert list(normal.parent.iterdir()) == [normal]
    assert result.execution_report.is_relative_to(outputs / "dry-run")
    report = json.loads(result.execution_report.read_text(encoding="utf-8"))
    assert report["dry_run"] is True and report["wechat_skipped"] is True
    assert result.stages[-1].skipped == "dry_run"
    with session_factory() as session:
        assert session.scalar(select(func.count()).select_from(JobRun)) == 0
        assert session.scalar(select(func.count()).select_from(SourceRun)) == 0
        assert session.scalar(select(func.count()).select_from(PublicationRecord)) == 0
        preserved_lock = session.scalar(select(JobLockRecord))
        assert preserved_lock is not None and preserved_lock.run_id == "older-run"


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


def test_run_pipeline_partial_source_failure_degrades_and_pushes_collected_news(
    tmp_config_dir: Path,
    tmp_db_url: str,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """部分信源失败保留降级记录, 已采集稿件继续上传。"""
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
    pushed: list[str] = []

    def push(*args: object, **kwargs: object) -> dict[str, str]:
        pushed.append(str(kwargs["edition_id"]))
        return {"draft_media_id": "test-draft"}

    monkeypatch.setattr("club_news.jobs.runner.push_edition_draft", push)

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
    assert wechat_outcome.degraded is False
    assert wechat_outcome.skipped is None
    assert len(pushed) == 1

    with session_factory() as session:
        job = session.get(JobRun, result.job_run_id)
        assert job is not None
        assert job.status == JobStatus.PARTIAL_SUCCESS.value
        assert session.scalar(select(func.count()).select_from(PublicationRecord)) == 0
        stage = session.scalar(
            select(StageRun).where(
                StageRun.job_run_id == result.job_run_id, StageRun.stage == "wechat"
            )
        )
        assert stage is not None and stage.status == StageStatus.SUCCESS.value


def test_run_pipeline_wechat_records_skip_without_credentials(
    tmp_config_dir: Path,
    tmp_db_url: str,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """缺少密钥明确记录跳过, 不降级也不失败。"""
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
    assert wechat_outcome.skipped == "missing_credentials"
    report = json.loads(result.execution_report.read_text(encoding="utf-8"))
    assert report["wechat_skipped"] is True


@pytest.mark.parametrize(
    ("auto_push", "enabled", "reason"),
    [(False, True, "auto_push_disabled"), (True, False, "wechat_disabled")],
)
def test_wechat_disabled_stage_never_uploads_and_records_reason(
    tmp_config_dir: Path,
    tmp_db_url: str,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    auto_push: bool,
    enabled: bool,
    reason: str,
) -> None:
    bundle, session_factory, registry = _prepare(tmp_config_dir, tmp_db_url)
    bundle = bundle.model_copy(
        update={"wechat": WechatConfig(auto_push=auto_push, enabled=enabled)}
    )

    def forbidden_upload(*args: object, **kwargs: object) -> None:
        pytest.fail("关闭推送时不得调用上传")

    monkeypatch.setattr("club_news.jobs.runner.push_edition_draft", forbidden_upload)
    result = run_pipeline(
        bundle=bundle,
        club_id="inter",
        since=NOW - timedelta(hours=12),
        report_date=REPORT_DATE,
        session_factory=session_factory,
        outputs_root=tmp_path / "outputs",
        registry=registry,
        resume_from="wechat",
    )
    assert result.status == JobStatus.SUCCESS
    assert result.stages[0].skipped == reason
    report = json.loads(result.execution_report.read_text(encoding="utf-8"))
    assert report["wechat_skipped"] is True
    assert report["stages"][0]["skip_reason"]
    with session_factory() as session:
        stage = session.scalar(select(StageRun).where(StageRun.job_run_id == result.job_run_id))
        assert stage is not None and stage.status == "skipped"
        assert stage.stats["skipped"] == reason


def test_wechat_uploaded_stage_persists_draft_receipt(
    tmp_config_dir: Path,
    tmp_db_url: str,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    bundle, session_factory, registry = _prepare(tmp_config_dir, tmp_db_url)
    bundle = bundle.model_copy(update={"wechat": WechatConfig(auto_push=True)})
    monkeypatch.setenv("WECHAT_APP_ID", "test-app")
    monkeypatch.setenv("WECHAT_APP_SECRET", "test-secret")

    def upload(session: Session, *, edition_id: str, **kwargs: object) -> dict[str, object]:
        return {"edition_id": edition_id, "draft_media_id": "draft-receipt", "reused": False}

    monkeypatch.setattr("club_news.jobs.runner.push_edition_draft", upload)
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
    assert result.stages[-1].skipped is None
    report = json.loads(result.execution_report.read_text(encoding="utf-8"))
    assert report["wechat_skipped"] is False
    with session_factory() as session:
        stage = session.scalar(
            select(StageRun).where(
                StageRun.job_run_id == result.job_run_id, StageRun.stage == "wechat"
            )
        )
        assert stage is not None and stage.status == "success"
        assert stage.stats["draft_media_id"] == "draft-receipt"
        assert stage.stats["edition_id"]
