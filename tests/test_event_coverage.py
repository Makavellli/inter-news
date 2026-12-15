"""事件选稿的完整覆盖、跨期依据及流水线冻结回归。"""

import json
from datetime import date, timedelta
from pathlib import Path
from typing import Any

import pytest

from club_news.ai.polish import ClubRelevance, MockPolishProvider, PolishResult
from club_news.config.loader import ConfigLoadError, load_config
from club_news.jobs.runner import run_pipeline
from club_news.pipeline.coverage import apply_summary_guard, previous_coverage, validate_plan
from club_news.pipeline.snapshot import build_snapshot_payload
from club_news.sources.registry import SourceRegistry
from club_news.storage.models import InputSnapshotRecord, JobRun, PublicationRecord
from tests.test_runner_cards import NOW, REPORT_DATE, FakeAdapter, _prepare


def test_optional_coverage_configuration_preserves_old_configs(tmp_config_dir: Path) -> None:
    assert not load_config(tmp_config_dir).editorial.coverage.enabled
    policy_path = tmp_config_dir / "coverage.yaml"
    policy_path.write_text("schema_version: 1\nenabled: false\nhistory_days: 3\n", encoding="utf-8")
    assert load_config(tmp_config_dir).editorial.coverage.history_days == 3
    policy_path.write_text("schema_version: 2\nenabled: true\n", encoding="utf-8")
    with pytest.raises(ConfigLoadError, match="schema_version"):
        load_config(tmp_config_dir)


@pytest.mark.parametrize(
    "fault", ["missing", "duplicate", "invented", "no_history", "fake_history", "merge_repeat"]
)
def test_bad_plan_cannot_silently_lose_news(fault: str) -> None:
    groups: list[dict[str, Any]] = [
        {"story_ids": ["a"], "kind": "summary", "reason": "本场战报"},
        {"story_ids": ["b"], "kind": "interview", "reason": "重要人物独立采访"},
    ]
    if fault == "missing":
        groups.pop()
    elif fault == "duplicate":
        groups[1]["story_ids"].append("a")
    elif fault == "invented":
        groups[1]["story_ids"] = ["unknown"]
    elif fault == "no_history":
        groups[0]["kind"] = "repeat"
    elif fault == "fake_history":
        groups[0].update(kind="repeat", previous_refs=["future"])
    else:
        groups = [
            {
                "story_ids": ["a", "b"],
                "kind": "repeat",
                "reason": "不应整组排除",
                "previous_refs": ["previous"],
            }
        ]
    with pytest.raises(ValueError):
        validate_plan({"groups": groups}, {"a", "b"}, {"previous"})


@pytest.mark.parametrize("kind", ["commentary", "update", "other"])
def test_independent_group_keeps_each_story_separate(kind: str) -> None:
    plan = validate_plan(
        {"groups": [{"story_ids": ["a", "b"], "kind": kind, "reason": "模型错误合组"}]},
        {"a", "b"},
        set(),
    )
    assert [(group.kind, group.story_ids) for group in plan.groups] == [
        (kind, ["a"]),
        (kind, ["b"]),
    ]


def test_invalid_plan_reports_exact_ids_for_correction() -> None:
    with pytest.raises(ValueError) as error:
        validate_plan(
            {"groups": [{"story_ids": ["a", "a", "unknown"], "kind": "summary", "reason": "test"}]},
            {"a", "b"},
            set(),
        )
    assert "missing=['b']" in str(error.value)
    assert "duplicate=['a']" in str(error.value)
    assert "unknown=['unknown']" in str(error.value)


def test_repeat_keeps_new_progress_and_important_interview() -> None:
    kinds = ["repeat", "interview", "commentary", "update"]
    plan = validate_plan(
        {
            "groups": [
                {
                    "story_ids": [kind],
                    "kind": kind,
                    "reason": kind,
                    "previous_refs": ["yesterday"] if kind == "repeat" else [],
                }
                for kind in kinds
            ]
        },
        set(kinds),
        {"yesterday"},
    )
    assert [g.kind for g in plan.groups if g.kind != "repeat"] == kinds[1:]


def test_same_event_new_article_cannot_republish_whole_match() -> None:
    plan = validate_plan(
        {
            "groups": [
                {
                    "story_ids": ["new-url-recap"],
                    "kind": "summary",
                    "reason": "same match",
                    "previous_refs": ["yesterday-result"],
                },
                {
                    "story_ids": ["important-interview"],
                    "kind": "interview",
                    "reason": "new interview",
                    "previous_refs": ["yesterday-result"],
                },
                {"story_ids": ["new-nomination"], "kind": "update", "reason": "new vote"},
            ]
        },
        {"new-url-recap", "important-interview", "new-nomination"},
        {"yesterday-result"},
    )
    assert [g.kind for g in apply_summary_guard(plan).groups] == ["repeat", "interview", "update"]


@pytest.mark.parametrize("primary_subject_only", [False, True])
def test_run_freezes_merged_evidence_and_keeps_legacy_report_consistent(
    primary_subject_only: bool,
    tmp_config_dir: Path,
    repo_config_dir: Path,
    tmp_db_url: str,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    bundle, factory, registry = _prepare(tmp_config_dir, tmp_db_url)
    bundle.scoring.confidence.publisher_confidence = {"fcinternews": 0.6}
    bundle.clustering.title_similarity_threshold = 1.0

    bundle.editorial.primary_subject_only = primary_subject_only
    merged_tasks: list[dict[str, Any]] = []

    class ScopedPolisher(MockPolishProvider):
        def polish_story(self, story, items, facts, *, target_language):  # type: ignore[no-untyped-def]
            if story.data.get("editorial_task"):
                merged_tasks.append(story.data)
                assert bool(story.data.get("club_scope_policy")) == primary_subject_only
            result = super().polish_story(story, items, facts, target_language=target_language)
            return PolishResult(
                result.title_zh,
                result.body_zh,
                club_relevance=ClubRelevance(
                    in_scope=True,
                    relation="club",
                    reason="原文明确报道本俱乐部",
                    source_indices=[0],
                )
                if primary_subject_only
                else None,
            )

    monkeypatch.setattr(
        "club_news.jobs.runner.build_polish_provider", lambda *a, **kw: ScopedPolisher()
    )
    monkeypatch.setattr(
        "club_news.pipeline.coverage.build_polish_provider", lambda *a, **kw: ScopedPolisher()
    )

    class DistinctAdapter(FakeAdapter):
        async def collect(self, source, since, http):  # type: ignore[no-untyped-def]
            result = await super().collect(source, since, http)
            result.items[0].content = (
                result.items[0].content or ""
            ) + f" Separate reporting by {source.id}."
            return result

    registry = SourceRegistry(
        [DistinctAdapter("inter_official_news"), DistinctAdapter("fcinternews")]
    )
    bundle.editorial.coverage.enabled = True
    bundle.prompts["coverage.plan.v1"] = load_config(repo_config_dir).prompts["coverage.plan.v1"]

    raw_body = "原文证据" * 45_001
    planned_items: list[dict[str, Any]] = []
    planning_prompts: list[str] = []

    def build_large_snapshot(*args: Any, **kwargs: Any) -> dict[str, Any]:
        payload: dict[str, Any] = build_snapshot_payload(*args, **kwargs)
        payload["items"][0]["latest_body"] = raw_body
        return payload

    def plan(config: object, prompt: str, request: dict[str, Any]) -> dict[str, Any]:
        assert len(json.dumps(request, ensure_ascii=False)) <= 180_000
        planned_items[:] = request["current"]
        planning_prompts.append(prompt)
        if len(planning_prompts) == 1:
            return {"groups": []}
        if len(planning_prompts) == 2:
            assert request["previous_invalid_plan"] == {"groups": []}
            for entry in request["current"]:
                assert entry["story_id"] in prompt
        return {
            "groups": [
                {
                    "story_ids": [entry["story_id"] for entry in request["current"]],
                    "kind": "summary",
                    "reason": "同场战报的两个发布者",
                    "previous_refs": [request["history"][0]["ref"]] if request["history"] else [],
                }
            ]
        }

    monkeypatch.setattr("club_news.pipeline.snapshot.build_snapshot_payload", build_large_snapshot)
    monkeypatch.setattr("club_news.pipeline.coverage.generate_coverage_plan", plan)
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
    assert len(merged_tasks) == 1
    assert len(planning_prompts) == 2
    assert "事件选稿必须完整覆盖本期ID" in planning_prompts[1]
    with factory() as session:
        job = session.get(JobRun, result.job_run_id)
        assert job is not None
        snapshot = session.get(InputSnapshotRecord, job.data["input_snapshot_id"])
        assert snapshot is not None
        assert len(snapshot.payload["items"]) == 1
        candidates = snapshot.payload["coverage"]["candidates"]
        assert len(candidates) == 2
        assert candidates[0]["latest_body"] == raw_body
        assert {item["story_id"]: item["body_zh"] for item in planned_items} == {
            item["story_id"]: item["body_zh"] for item in candidates
        }
        merged = snapshot.payload["items"][0]
        assert len(merged["source_refs"]) == len(merged["member_ids"]) == 2
        assert merged["confidence"] == min(
            e["confidence"] for e in snapshot.payload["coverage"]["candidates"]
        )
    report = json.loads(
        (tmp_path / REPORT_DATE / "inter/daily-news.json").read_text(encoding="utf-8")
    )
    assert sum(len(items) for items in report["sections"].values()) == 1
    assert sum(len(i["sources"]) for items in report["sections"].values() for i in items) == 2
    next_day = (date.fromisoformat(REPORT_DATE) + timedelta(days=1)).isoformat()
    with factory() as session:
        session.add(
            PublicationRecord(
                club_id="inter",
                business_date=REPORT_DATE,
                edition_id=job.data["edition_id"],
                channel_id="wechat",
                status="pushed",
                external_id="previous-draft",
            )
        )
        session.commit()
        assert (
            previous_coverage(
                session,
                club_id="inter",
                business_date=REPORT_DATE,
                profile_id=bundle.editorial.default_profile,
                history_days=7,
            )
            == []
        )
        assert (
            len(
                previous_coverage(
                    session,
                    club_id="inter",
                    business_date=next_day,
                    profile_id=bundle.editorial.default_profile,
                    history_days=7,
                )
            )
            == 1
        )
        assert (
            previous_coverage(
                session,
                club_id="inter",
                business_date=next_day,
                profile_id="another-profile",
                history_days=7,
            )
            == []
        )
    second = run_pipeline(
        bundle=bundle,
        club_id="inter",
        since=NOW - timedelta(hours=24),
        report_date=next_day,
        session_factory=factory,
        outputs_root=tmp_path,
        registry=registry,
    )
    assert second.status.value == "success", second.stages
    with factory() as session:
        second_job = session.get(JobRun, second.job_run_id)
        assert second_job is not None
        second_snapshot = session.get(InputSnapshotRecord, second_job.data["input_snapshot_id"])
        assert second_snapshot is not None
        assert second_snapshot.payload["items"] == []
        assert all(
            g["kind"] == "repeat" for g in second_snapshot.payload["coverage"]["plan"]["groups"]
        )
