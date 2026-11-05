"""同一原站文章更新后必须使用新正文, 历史证据和 Edition 保持不变。"""

import asyncio
import json
from datetime import datetime, timedelta
from pathlib import Path

import httpx
import pytest
from sqlalchemy import select

from club_news.config.loader import load_config
from club_news.config.models import ClusteringConfig, SourceConfig
from club_news.jobs.runner import run_pipeline
from club_news.pipeline.clusterer import _cluster
from club_news.sources.base import CollectionResult
from club_news.sources.http import HttpClient
from club_news.sources.inter_official import InterOfficialSourceAdapter
from club_news.sources.registry import SourceRegistry
from club_news.storage.models import InputSnapshotRecord, JobRun, NewsItemRecord
from club_news.storage.repository import NewsItemRepository
from tests.test_editor import _item, _seed
from tests.test_runner_cards import NOW, REPORT_DATE, FakeAdapter, _prepare


def test_source_revisions_are_immutable_idempotent_and_support_reverts(tmp_db_url: str) -> None:
    original = _item("inter_official_news", "fixtures", "Fixtures", "Old first match preview.")
    original.published_at = NOW - timedelta(days=20)
    original.collected_at = original.published_at
    factory = _seed(tmp_db_url, [original])
    with factory() as session:
        repo = NewsItemRepository(session)
        old_id = repo.ids_for([original])[0]
        updated = original.model_copy(
            update={"published_at": NOW, "collected_at": NOW, "content": "Updated third round."}
        )
        assert repo.upsert([updated]) == 1
        new_id = repo.ids_for([updated])[0]
        assert new_id != old_id
        assert repo.upsert([updated]) == 0
        # 时钟并列时仍必须选择修订链的最新版本。
        rows = list(session.scalars(select(NewsItemRecord)))
        for row in rows:
            row.created_at = NOW
        session.flush()
        assert repo.ids_for([updated]) == [new_id]
        assert session.get(NewsItemRecord, old_id).content == original.content  # type: ignore[union-attr]
        assert [[r.id for r in g] for g in _cluster(rows, ClusteringConfig())] == [[new_id]]
        reverted = updated.model_copy(update={"content": original.content})
        assert repo.upsert([reverted]) == 1
        reverted_id = repo.ids_for([reverted])[0]
        assert reverted_id not in {old_id, new_id}
        rows = list(session.scalars(select(NewsItemRecord)))
        assert [[r.id for r in g] for g in _cluster(rows, ClusteringConfig())] == [[reverted_id]]
        assert repo.upsert([reverted]) == 0
        with pytest.raises(ValueError, match="较旧原文"):
            repo.upsert([original.model_copy(update={"content": "Stale cached response."})])


def test_author_update_creates_revision_without_overwriting_evidence(tmp_db_url: str) -> None:
    original = _item("fcinternews", "editorial", "Comment", "Tactical opinion.")
    factory = _seed(tmp_db_url, [original])
    with factory() as session:
        repo = NewsItemRepository(session)
        old_id = repo.ids_for([original])[0]
        credited = original.model_copy(update={"author": "Named Writer"})
        assert repo.upsert([credited]) == 1
        assert repo.ids_for([credited]) != [old_id]
        assert session.get(NewsItemRecord, old_id).author is None  # type: ignore[union-attr]
        assert repo.upsert([credited]) == 0


@pytest.mark.parametrize("changed", [False, True])
def test_pipeline_uses_updated_body_and_rejects_date_only_refresh(
    tmp_config_dir: Path, tmp_db_url: str, tmp_path: Path, changed: bool
) -> None:
    bundle, factory, _ = _prepare(tmp_config_dir, tmp_db_url)
    bundle.sources = [s for s in bundle.sources if s.id == "inter_official_news"]
    original = _item(
        "inter_official_news",
        "inter_official_news-1",
        "Story from inter_official_news",
        "Official: Inter completed the signing for Player A.",
    )
    original.url = original.canonical_url = "https://example.com/inter_official_news"
    original.published_at = NOW - timedelta(days=20)
    original.collected_at = original.published_at
    with factory() as session:
        NewsItemRepository(session).upsert([original])
        old_id = NewsItemRepository(session).ids_for([original])[0]
        session.commit()

    class RefreshedAdapter(FakeAdapter):
        async def collect(
            self, source: SourceConfig, since: datetime, http: HttpClient
        ) -> CollectionResult:
            result = await super().collect(source, since, http)
            if changed:
                result.items[0].content = "Updated third round results and next fixture."
            return result

    run = run_pipeline(
        bundle=bundle,
        club_id="inter",
        since=NOW - timedelta(hours=24),
        report_date=REPORT_DATE,
        session_factory=factory,
        outputs_root=tmp_path,
        registry=SourceRegistry([RefreshedAdapter("inter_official_news")]),
    )
    assert run.status.value == "success", run.stages
    with factory() as session:
        job = session.get(JobRun, run.job_run_id)
        assert job is not None
        snapshot = session.get(InputSnapshotRecord, job.data["input_snapshot_id"])
        assert snapshot is not None
        if changed:
            assert job.data["input_news_item_ids"] != [old_id]
            assert len(snapshot.payload["items"]) == 1
            assert snapshot.payload["items"][0]["latest_body"].startswith("Updated third round")
            assert old_id not in snapshot.payload["items"][0]["member_ids"]
        else:
            assert snapshot.payload["items"] == []
            coverage = json.loads(
                (tmp_path / REPORT_DATE / "inter/content-coverage.json").read_text(encoding="utf-8")
            )
            assert coverage["items"][0]["reason"] == "outside_publication_window"
            assert coverage["scope_unreviewed_count"] == 0


@pytest.mark.parametrize("list_date", [None, NOW.isoformat()])
def test_official_detail_date_is_checked_after_fetch(
    repo_config_dir: Path, list_date: str | None
) -> None:
    source = load_config(repo_config_dir).sources[0]

    def handler(request: httpx.Request) -> httpx.Response:
        props = (
            {"newsCarousel": [{"slug": "fixture", "title": "Fixtures", "date": list_date}]}
            if str(request.url) == str(source.homepage)
            else {"page": {"date": (NOW - timedelta(days=20)).isoformat()}, "totalText": "Old."}
        )
        data = json.dumps({"props": {"pageProps": props}})
        return httpx.Response(
            200, text=f'<script id="__NEXT_DATA__" type="application/json">{data}</script>'
        )

    result = asyncio.run(
        InterOfficialSourceAdapter().collect(
            source,
            NOW - timedelta(days=1),
            HttpClient(transport=httpx.MockTransport(handler), max_retries=0),
        )
    )
    assert result.items == []
