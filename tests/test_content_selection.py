"""真实漏稿根因回归: 聚类、来源限定、配置与运行输入绑定。"""

from __future__ import annotations

import json
from datetime import datetime, timedelta
from pathlib import Path

import pytest
from pydantic import ValidationError
from sqlalchemy import select
from sqlalchemy.orm import Session

from club_news.config.loader import load_config
from club_news.config.models import ClusteringConfig, ConfigBundle, SourceConfig, WechatConfig
from club_news.jobs.runner import run_pipeline
from club_news.pipeline.classify import classify_stories
from club_news.pipeline.clusterer import _cluster, cluster_stories
from club_news.pipeline.compose import compose_edition
from club_news.pipeline.provenance import analyze_provenance
from club_news.pipeline.rank import rank_stories
from club_news.pipeline.scorer import score_stories
from club_news.sources.base import CollectionResult
from club_news.sources.http import HttpClient
from club_news.storage.models import (
    EditionRunRecord,
    FactRecord,
    InputSnapshotRecord,
    JobRun,
    NewsItemRecord,
    StoryClassificationRecord,
    StoryDecisionRecord,
)
from club_news.storage.repository import NewsItemRepository
from tests.test_runner_cards import NOW, REPORT_DATE, _prepare
from tests.test_scorer import _item, _seed


@pytest.mark.parametrize(
    "titles,offset",
    [
        (("Walter - The Streak", "Walter - The Return"), 22 * 24),
        (
            (
                "The official line-ups for Inter vs. Parma",
                "The official line-ups for Venezia vs. Inter",
            ),
            18 * 24,
        ),
        (
            (
                "Bologna vs. Inter, Chivu's press conference on Friday",
                "AC Milan vs. Inter, Chivu's press conference on Friday",
            ),
            15 * 24,
        ),
        (
            (
                "The official line-ups for Inter vs. Parma",
                "The official line-ups for Inter vs. Milan",
            ),
            0,
        ),
    ],
)
def test_distinct_same_source_events_never_merge(titles: tuple[str, str], offset: int) -> None:
    rows = [
        NewsItemRecord(
            id=str(index),
            title=title,
            source_id="official",
            canonical_url=f"https://test/{index}",
            published_at=NOW + timedelta(hours=index * offset),
            collected_at=NOW,
        )
        for index, title in enumerate(titles)
    ]
    assert len(_cluster(rows, ClusteringConfig())) == 2


def test_cross_source_clustering_is_bounded_and_membership_is_unique() -> None:
    rows = [
        NewsItemRecord(
            id=str(index),
            title="Inter announce a new training centre",
            source_id=f"source-{index}",
            canonical_url=f"https://test/{index}",
            body_hash="same",
            normalized_body="real body",
            published_at=NOW + timedelta(hours=offset),
            collected_at=NOW,
        )
        for index, offset in enumerate([0, 12, 25])
    ]
    groups = _cluster(rows, ClusteringConfig())
    assert sorted(len(group) for group in groups) == [1, 2]
    rows[1].canonical_url = rows[0].canonical_url
    groups = _cluster(rows, ClusteringConfig())
    assert sorted(item.id for group in groups for item in group) == ["0", "1", "2"]


@pytest.mark.parametrize(
    "titles",
    [
        ("Inter vs. Milan, Chivu's press conference", "Inter vs. Monza, Chivu's press conference"),
        ("Inter announce signing of Player A", "Inter announce signing of Player B"),
        ("Inter win the match 2-0", "Inter win the match 3-0"),
    ],
)
def test_cross_source_template_titles_need_matching_event_details(titles: tuple[str, str]) -> None:
    rows = [
        NewsItemRecord(
            id=str(i),
            title=title,
            source_id=f"source-{i}",
            canonical_url=f"https://test/{i}",
            published_at=NOW,
            collected_at=NOW,
        )
        for i, title in enumerate(titles)
    ]
    assert len(_cluster(rows, ClusteringConfig(title_similarity_threshold=0.78))) == 2


@pytest.mark.parametrize("publisher", ["fcinternews", "football_italia"])
def test_configured_publisher_is_qualified_and_conflict_still_holds(
    tmp_config_dir: Path, tmp_db_url: str, publisher: str
) -> None:
    factory = _seed(
        tmp_db_url,
        [
            _item(publisher, "media", 'Player: "An important win"', "A direct interview."),
            _item("unknown", "unknown", "Unsupported report", "An unattributed claim."),
            _item(
                "inter_official_news", "conflict", "Official statement", "Conflicting statement."
            ),
        ],
    )
    bundle = load_config(tmp_config_dir)
    bundle.scoring.confidence.publisher_confidence = {publisher: 0.60}
    with factory() as session:
        cluster_stories(session, club_id="inter", rules=bundle.clustering)
        analyze_provenance(session, club_id="inter", reporters=bundle.reporters)
        from club_news.storage.models import StoryRecord

        conflict = session.scalar(
            select(StoryRecord).where(StoryRecord.title == "Official statement")
        )
        assert conflict is not None
        session.add(
            FactRecord(
                story_id=conflict.id,
                club_id="inter",
                statement="disputed",
                category="other",
                status="conflict",
                source_type="official",
            )
        )
        session.flush()
        score_stories(session, club_id="inter", rules=bundle.scoring)
        decisions = list(session.scalars(select(StoryDecisionRecord)))
        media = next(row for row in decisions if row.confidence == 0.60)
        assert media.qualifier and media.publish_level == "brief"
        assert media.explanation["independent_origins"] == 0
        assert media.explanation["publisher_confidence"] == {publisher: 0.60}
        assert sum(row.publish_level == "hold" for row in decisions) == 2


@pytest.mark.parametrize("fault", ["missing_module", "unknown_publisher", "negative_capacity"])
def test_configuration_rejects_silent_selection_mistakes(repo_config_dir: Path, fault: str) -> None:
    data = load_config(repo_config_dir).model_dump()
    if fault == "missing_module":
        del data["editorial"]["profiles"][0]["module_capacity"]["club_business"]
    elif fault == "unknown_publisher":
        data["scoring"]["confidence"]["publisher_confidence"]["typo"] = 0.6
    else:
        data["editorial"]["profiles"][0]["module_capacity"]["club_business"] = -1
    with pytest.raises(ValidationError):
        ConfigBundle.model_validate(data)


def test_pipeline_binds_fetched_input_and_reuses_existing_articles(
    tmp_config_dir: Path, tmp_db_url: str, tmp_path: Path
) -> None:
    bundle, factory, registry = _prepare(tmp_config_dir, tmp_db_url)
    with factory() as session:
        # 刚好在24小时边缘的旧新闻不属于本次实际抓取集合。
        old = _item("inter_official_news", "old", "Yesterday's match result", "Yesterday only.")
        old.collected_at = NOW - timedelta(hours=23, minutes=59)
        NewsItemRepository(session).upsert([old])
        session.commit()
    outputs = tmp_path / "outputs"
    ids: list[str] = []
    run_ids: set[str] = set()
    for _ in range(2):
        result = run_pipeline(
            bundle=bundle,
            club_id="inter",
            since=NOW - timedelta(hours=24),
            report_date=REPORT_DATE,
            session_factory=factory,
            outputs_root=outputs,
            registry=registry,
        )
        assert result.status.value == "success", result.stages
        with factory() as session:
            job = session.get(JobRun, result.job_run_id)
            assert job is not None and len(job.data["input_news_item_ids"]) == 2
            ids.append(job.data["edition_id"])
            edition = session.get(EditionRunRecord, ids[-1])
            assert edition is not None
            snapshot = session.get(InputSnapshotRecord, edition.input_snapshot_id)
            assert snapshot is not None
            assert all(entry["title"] != old.title for entry in snapshot.payload["items"])
            # 内容快照可复用, 只能引用本次或本测试此前运行的输入。
            run_ids.add(result.job_run_id)
            assert snapshot.source_run_id in run_ids
        coverage = json.loads(
            (outputs / REPORT_DATE / "inter" / "content-coverage.json").read_text()
        )
        assert coverage["collected_count"] == 2
        assert coverage["candidate_count"] == coverage["selected_count"]
        assert all(entry["reason"] == "selected" for entry in coverage["items"])
    assert ids


def test_resume_keeps_original_collection_health_and_exact_edition(
    tmp_config_dir: Path, tmp_db_url: str, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from club_news.sources.registry import SourceRegistry
    from tests.test_runner_cards import FailingAdapter, FakeAdapter

    bundle, factory, _ = _prepare(tmp_config_dir, tmp_db_url)
    bundle.wechat = WechatConfig(auto_push=True)
    monkeypatch.setenv("WECHAT_APP_ID", "test")
    monkeypatch.setenv("WECHAT_APP_SECRET", "test")

    pushed: list[str] = []

    def push(*args: object, **kwargs: object) -> dict[str, str]:
        pushed.append(str(kwargs["edition_id"]))
        return {"draft_media_id": "test-draft"}

    monkeypatch.setattr("club_news.jobs.runner.push_edition_draft", push)
    registry = SourceRegistry([FakeAdapter("inter_official_news"), FailingAdapter("fcinternews")])
    first = run_pipeline(
        bundle=bundle,
        club_id="inter",
        since=NOW - timedelta(hours=24),
        report_date=REPORT_DATE,
        session_factory=factory,
        outputs_root=tmp_path,
        registry=registry,
    )
    assert first.status.value == "partial_success"
    resumed = run_pipeline(
        bundle=bundle,
        club_id="inter",
        since=NOW,
        report_date=REPORT_DATE,
        session_factory=factory,
        outputs_root=tmp_path,
        registry=registry,
        resume_from="wechat",
    )
    assert resumed.status.value == "success"
    assert resumed.stages[0].skipped is None
    assert len(pushed) == 2 and pushed[0] == pushed[1]


def test_resume_without_bound_input_cannot_push_latest_edition(
    tmp_config_dir: Path, tmp_db_url: str, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    bundle, factory, registry = _prepare(tmp_config_dir, tmp_db_url)
    bundle.wechat = WechatConfig(auto_push=True)
    monkeypatch.setenv("WECHAT_APP_ID", "test")
    monkeypatch.setenv("WECHAT_APP_SECRET", "test")
    result = run_pipeline(
        bundle=bundle,
        club_id="inter",
        since=NOW,
        report_date=REPORT_DATE,
        session_factory=factory,
        outputs_root=tmp_path,
        registry=registry,
        resume_from="wechat",
    )
    assert result.status.value == "failed"
    assert "采集集合" in str(result.stages[-1].error)


def test_complete_profile_keeps_all_eligible_news_and_logs_capacity_exclusions(
    repo_config_dir: Path, tmp_db_url: str, tmp_path: Path
) -> None:
    bundle = load_config(repo_config_dir)
    bundle.editorial.primary_subject_only = False  # 本测试只验证栏目/容量契约。
    news = [
        _item("inter_official_news", "stadium", "Inter unveil new stadium", "A stadium project."),
        _item(
            "inter_official_news", "history", "Historic derby numbers", "History at the stadium."
        ),
        _item("inter_official_news", "tv", "Milan vs. Inter: where to watch on TV", "Live on TV."),
        _item(
            "fcinternews", "life", "Dimarco e Giulia di nuovo genitori: è nato Nathan", "Family."
        ),
        *[
            _item("fcinternews", str(n), f'Coach {n}: "We are ready"', f"Interview {n}.")
            for n in range(6)
        ],
    ]
    factory = _seed(tmp_db_url, news)
    with factory() as session:
        cluster_stories(session, club_id="inter", rules=bundle.clustering)
        analyze_provenance(session, club_id="inter", reporters=bundle.reporters)
        score_stories(session, club_id="inter", rules=bundle.scoring)
        classify_stories(
            session,
            club_id="inter",
            rules=bundle.classification,
            authority_source_ids={"inter_official_news"},
        )
        categories = {
            row.story_id: row.category for row in session.scalars(select(StoryClassificationRecord))
        }
        from club_news.storage.models import StoryRecord

        by_title = {row.title: categories[row.id] for row in session.scalars(select(StoryRecord))}
        assert by_title[news[1].title] == "history"
        assert by_title[news[2].title] == "next_up"
        assert by_title[news[3].title] == "player_life"
        rank_stories(
            session,
            club_id="inter",
            business_date=REPORT_DATE,
            ranking=bundle.ranking,
            editorial=bundle.editorial,
            authority_source_ids={"inter_official_news"},
        )
        complete = compose_edition(
            session,
            club_id="inter",
            business_date=REPORT_DATE,
            outputs_root=tmp_path,
            editorial=bundle.editorial,
        )
        folder = tmp_path / REPORT_DATE / "inter" / "editions" / "daily-default"
        audit = json.loads((folder / complete.id / "selection.json").read_text(encoding="utf-8"))
        assert audit["candidate_count"] == audit["selected_count"] == len(news)
        profile = bundle.editorial.profiles[0]
        profile.module_capacity["press_conference"] = 2
        limited = compose_edition(
            session,
            club_id="inter",
            business_date=REPORT_DATE,
            outputs_root=tmp_path,
            editorial=bundle.editorial,
            profile_version="capacity-test",
        )
        audit = json.loads((folder / limited.id / "selection.json").read_text(encoding="utf-8"))
        assert sum(entry["reason"] == "module_capacity" for entry in audit["items"]) == 4


def test_wechat_pushes_bound_edition_even_when_a_newer_one_exists(
    tmp_config_dir: Path, tmp_db_url: str, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    import club_news.jobs.runner as runner

    bundle, factory, registry = _prepare(tmp_config_dir, tmp_db_url)
    bundle.wechat = WechatConfig(auto_push=True)
    monkeypatch.setenv("WECHAT_APP_ID", "test")
    monkeypatch.setenv("WECHAT_APP_SECRET", "test")
    dispatch = runner._dispatch
    other_ids: list[str] = []

    def insert_later_edition(session: Session, **kwargs: object) -> object:
        result = dispatch(session, **kwargs)  # type: ignore[arg-type]
        if kwargs["stage"] == "cards":
            first = session.scalar(select(EditionRunRecord))
            assert first is not None
            later = EditionRunRecord(
                club_id="inter",
                business_date=REPORT_DATE,
                profile_id="transfer-radar",
                profile_version="later",
                input_snapshot_id=first.input_snapshot_id,
                schema_version="1",
                config_hash="different",
            )
            session.add(later)
            session.flush()
            other_ids.append(later.id)
        return result

    def push(session: Session, *, edition_id: str, **kwargs: object) -> dict[str, str]:
        assert other_ids and edition_id not in other_ids
        job = session.scalar(select(JobRun))
        assert job is not None and job.data["edition_id"] == edition_id
        return {"edition_id": edition_id, "draft_media_id": "receipt"}

    monkeypatch.setattr(runner, "_dispatch", insert_later_edition)
    monkeypatch.setattr(runner, "push_edition_draft", push)
    result = run_pipeline(
        bundle=bundle,
        club_id="inter",
        since=NOW - timedelta(hours=24),
        report_date=REPORT_DATE,
        session_factory=factory,
        outputs_root=tmp_path,
        registry=registry,
    )
    assert result.status.value == "success", result.stages


@pytest.mark.parametrize("scope_required", [False, True])
def test_failed_translation_degrades_and_blocks_automatic_draft(
    tmp_config_dir: Path,
    tmp_db_url: str,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    scope_required: bool,
) -> None:
    from club_news.ai.polish import ClubRelevance, PolishResult
    from club_news.sources.registry import SourceRegistry
    from tests.test_runner_cards import FakeAdapter

    bundle, factory, _ = _prepare(tmp_config_dir, tmp_db_url)
    bundle.ai.provider = "openai_compat"
    bundle.editorial.primary_subject_only = scope_required
    bundle.wechat = WechatConfig(auto_push=True)
    bundle.scoring.confidence.publisher_confidence = {"fcinternews": 0.6}
    monkeypatch.setenv("WECHAT_APP_ID", "test")
    monkeypatch.setenv("WECHAT_APP_SECRET", "test")

    class DifferentBody(FakeAdapter):
        async def collect(
            self, source: SourceConfig, since: datetime, http: HttpClient
        ) -> CollectionResult:
            result = await super().collect(source, since, http)
            result.items[0].content = "An independent article with different body."
            return result

    class Provider:
        def polish_story(
            self, story: object, items: list[NewsItemRecord], facts: object, **kwargs: object
        ) -> PolishResult:
            if items[0].source_id == "fcinternews":
                raise ValueError("failed translation")
            return PolishResult(
                "中文标题",
                "完整中文正文",
                club_relevance=ClubRelevance(
                    in_scope=True, relation="club", reason="本俱乐部", source_indices=[0]
                )
                if scope_required
                else None,
            )

    def forbidden(*args: object, **kwargs: object) -> None:
        pytest.fail("must not upload untranslated stories")

    monkeypatch.setattr("club_news.jobs.runner.build_polish_provider", lambda *a, **k: Provider())
    monkeypatch.setattr("club_news.jobs.runner.push_edition_draft", forbidden)
    result = run_pipeline(
        bundle=bundle,
        club_id="inter",
        since=NOW - timedelta(hours=24),
        report_date=REPORT_DATE,
        session_factory=factory,
        outputs_root=tmp_path,
        registry=SourceRegistry([FakeAdapter("inter_official_news"), DifferentBody("fcinternews")]),
    )
    assert result.status.value == "partial_success", result.stages
    assert result.stages[-1].skipped == (
        "scope_review_incomplete" if scope_required else "editing_incomplete"
    )


def test_matchday_headline_cannot_promote_other_clubs_or_single_media_report(
    repo_config_dir: Path, tmp_db_url: str, tmp_path: Path
) -> None:
    from club_news.storage.models import EditorialContextRecord

    bundle = load_config(repo_config_dir)
    bundle.editorial.primary_subject_only = False  # 单独验证头条守卫。
    factory = _seed(
        tmp_db_url,
        [
            _item(
                "inter_official_news", "inter-stadium", "Inter unveil new stadium", "New stadium."
            ),
            _item(
                "inter_official_news",
                "other-result",
                "Fiorentina and Atalanta draw 2-2",
                "Other match.",
            ),
            _item("fcinternews", "inter-result", "Inter win 3-0", "A single media report."),
        ],
    )
    with factory() as session:
        cluster_stories(session, club_id="inter", rules=bundle.clustering)
        analyze_provenance(session, club_id="inter", reporters=bundle.reporters)
        score_stories(session, club_id="inter", rules=bundle.scoring)
        classify_stories(
            session,
            club_id="inter",
            rules=bundle.classification,
            authority_source_ids={"inter_official_news"},
        )
        session.add(
            EditorialContextRecord(
                club_id="inter",
                business_date=REPORT_DATE,
                context_id="matchday",
                label="比赛日",
                weight=1.0,
                rules_version="1",
                evidence={},
            )
        )
        session.flush()
        rank_stories(
            session,
            club_id="inter",
            business_date=REPORT_DATE,
            ranking=bundle.ranking,
            editorial=bundle.editorial,
            authority_source_ids={"inter_official_news"},
        )
        edition = compose_edition(
            session,
            club_id="inter",
            business_date=REPORT_DATE,
            outputs_root=tmp_path,
            editorial=bundle.editorial,
        )
        payload = json.loads(
            (
                tmp_path
                / REPORT_DATE
                / "inter/editions/daily-default"
                / edition.id
                / "edition.json"
            ).read_text(encoding="utf-8")
        )
        assert payload["modules"][0]["module_id"] == "headline"
        assert payload["modules"][0]["items"][0]["title"] == "Inter unveil new stadium"
        assert sum(len(m["items"]) for m in payload["modules"]) == 3
