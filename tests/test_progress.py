"""采集进度跟踪测试。"""

from __future__ import annotations

import json
from datetime import UTC, datetime, timedelta
from pathlib import Path

from sqlalchemy import func, select

from club_news.config.loader import load_config
from club_news.config.models import SourceConfig
from club_news.domain.news import NewsItem
from club_news.jobs.progress import ProgressTracker
from club_news.jobs.runner import STAGES, run_pipeline
from club_news.sources.base import CollectionResult, RetrievedArtifact, SourceAdapter
from club_news.sources.http import HttpClient, body_hash, utcnow
from club_news.sources.registry import SourceRegistry
from club_news.storage.db import create_engine, create_session_factory
from club_news.storage.migrations import upgrade_to_head
from club_news.storage.models import JobLockRecord, JobStatus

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


def test_progress_tracker_snapshot(tmp_path: Path) -> None:
    path = tmp_path / "progress.json"
    tracker = ProgressTracker(
        path,
        run_id="run-1",
        club_id="inter",
        report_date=REPORT_DATE,
        stages=["collect", "normalize"],
    )

    tracker.begin_stage("collect", 0)
    tracker.begin_source("fcinternews")
    tracker.finish_source("fcinternews", ok=True, items=3)

    snapshot = tracker.snapshot()
    assert snapshot["stage"] == "collect"
    assert snapshot["stage_index"] == 0
    assert snapshot["stage_total"] == 2
    assert snapshot["sources"][0]["status"] == "success"
    assert snapshot["sources"][0]["items"] == 3

    payload = json.loads(path.read_text(encoding="utf-8"))
    assert payload["run_id"] == "run-1"


def test_runner_writes_progress_file(tmp_config_dir: Path, tmp_db_url: str, tmp_path: Path) -> None:
    upgrade_to_head(tmp_db_url)
    bundle = load_config(tmp_config_dir)
    session_factory = create_session_factory(create_engine(tmp_db_url))
    registry = SourceRegistry([FakeAdapter("inter_official_news"), FakeAdapter("fcinternews")])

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
    progress_path = tmp_path / "outputs" / REPORT_DATE / "inter" / "progress.json"
    assert progress_path.is_file()
    payload = json.loads(progress_path.read_text(encoding="utf-8"))
    assert payload["stage"] in STAGES
    assert {s["source_id"] for s in payload["sources"]} == {
        "inter_official_news",
        "fcinternews",
    }
    assert all(s["status"] == "success" for s in payload["sources"])

    with session_factory() as session:
        assert session.scalar(select(func.count()).select_from(JobLockRecord)) == 0
