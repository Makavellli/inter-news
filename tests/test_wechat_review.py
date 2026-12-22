"""公众号审稿入口的结构化校验、上传门禁与重试回归。"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any, cast

import pytest
from sqlalchemy import select
from sqlalchemy.orm import Session

from club_news.config.loader import load_config
from club_news.config.models import (
    AIConfig,
    ConfigBundle,
    OpenAICompatAIConfig,
    PromptConfig,
    WechatReviewMode,
)
from club_news.storage.models import (
    EditionItemRecord,
    EditionRunRecord,
    InputSnapshotRecord,
    NewsItemRecord,
    PublicationRecord,
    utcnow,
)
from club_news.wechat.client import WechatApiError, WechatClient
from club_news.wechat.publisher import push_edition_draft
from club_news.wechat.review import (
    CONFIRM_PROMPT_ID,
    COPYEDIT_PROMPT_ID,
    PROMPT_ID,
    DraftReviewBlocked,
    _confirm_copyedits,
    list_draft_reviews,
)
from tests.test_wechat import _base_config, _FakeClient, _seed_edition, _session_factory


@pytest.mark.parametrize("review_mode", ["enforce", "auto_edit"])
def test_audits_package_before_upload_and_reuses_review_on_retry(
    tmp_db_url: str,
    tmp_config_dir: Path,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    review_mode: WechatReviewMode,
) -> None:
    connection = OpenAICompatAIConfig(
        model="review-model", api_key_env="REVIEW_API_KEY", base_url="https://example.com/v1"
    )
    bundle = load_config(tmp_config_dir)
    bundle.ai = AIConfig(
        connections={"qc": connection}, review_connection="qc", wechat_review=review_mode
    )
    bundle.prompts[PROMPT_ID] = PromptConfig(system_prompt="审稿")
    bundle.prompts[CONFIRM_PROMPT_ID] = PromptConfig(system_prompt="复核")
    bundle.prompts[COPYEDIT_PROMPT_ID] = PromptConfig(system_prompt="复核措辞")
    factory = _session_factory(tmp_db_url)
    client = _FakeClient()
    calls: list[list[str]] = []
    mode = "invalid"

    def mock_model(selected: OpenAICompatAIConfig, prompt: str, payload: str) -> dict[str, Any]:
        assert selected.model == "review-model"
        request = json.loads(payload)
        if prompt == "复核措辞":
            if mode == "block":
                return {
                    "verdicts": [
                        {"id": key, "confirmed": False, "reason": "没有足够依据"}
                        for key in request["proposed_edits"]
                    ]
                }
            edit = request["proposed_edits"]["1"]
            assert edit["before"] == "第一段。" and edit["after"] == "首段。"
            return {"verdicts": [{"id": "1", "confirmed": True, "reason": "含义一致"}]}
        if prompt == "复核":
            return {
                "verdicts": [
                    {
                        "id": item_id,
                        "confirmed": mode == "block" and item_id == "0",
                        "reason": "对照比分依据",
                    }
                    for item_id in request["proposed_blockers"]
                ]
            }
        items = request["items"]
        ids = [item["id"] for item in items]
        calls.append(ids)
        checks: list[dict[str, Any]] = [{"id": item_id, "issues": []} for item_id in ids]
        if mode == "invalid":
            if len(calls) == 2:
                assert "漏审" in prompt
            return {"checks": []}
        if ids == ["1"]:
            if mode == "warning" and "第一段。" not in items[0]["body"]:
                return {"checks": checks}
            assert items[0]["evidence"]["S1"]["body"] == "Inter won 2-0."
            assert items[0]["evidence"]["S1"]["author"] == "Source Reporter"
            checks[0]["issues"].append(
                {
                    "location": "body",
                    "category": "fact" if mode == "block" else "style",
                    "severity": "block" if mode == "block" else "warning",
                    "excerpt": "第一段。",
                    "explanation": "核对原文",
                    "suggestion": "按原文调整",
                    "evidence_ids": ["S1"],
                    "evidence_quote": "Inter won 2-0.",
                }
            )
            if mode == "block":
                checks[0]["issues"].append({**checks[0]["issues"][0], "excerpt": "第二段。"})
            else:
                issue = checks[0]["issues"][0]
                issue["replacement"] = "首段。"
                checks[0]["issues"].insert(0, {**issue, "excerpt": "2比0", "replacement": "3比0"})
        return {"checks": checks}

    def missing_cover(_url: str) -> tuple[bytes, str, str]:
        from httpx import ConnectError

        raise ConnectError("test download failed")

    monkeypatch.setattr("club_news.wechat.review.request_review_json", mock_model)
    monkeypatch.setattr("club_news.wechat.publisher._download_image", missing_cover)
    with factory() as session:
        edition = _seed_edition(session)
        story = session.scalar(select(EditionItemRecord))
        assert story is not None and story.body is not None
        story.story_id = "test-story"
        story.body += "\n\n国米2比0取胜。"
        raw = NewsItemRecord(
            club_id="inter",
            source_id="official",
            source_type="webpage",
            external_id="item",
            title="Match report",
            author="Source Reporter",
            url="https://example.com/a",
            canonical_url="https://example.com/a",
            content="Inter won 2-0.",
            collected_at=utcnow(),
        )
        session.add(raw)
        session.flush()
        session.add(
            InputSnapshotRecord(
                id=edition.input_snapshot_id,
                club_id="inter",
                business_date=edition.business_date,
                scope_key="inter:2026-08-22",
                snapshot_type="story_set",
                content_hash="snapshot-test",
                payload={"items": [{"story_id": story.story_id, "member_ids": [raw.id]}]},
            )
        )
        session.commit()

        def push(**kwargs: Any) -> dict[str, Any]:
            return push_edition_draft(
                session,
                edition_id=edition.id,
                config=_base_config(),
                config_root=tmp_config_dir,
                outputs_root=tmp_path,
                review_bundle=bundle,
                client=cast(WechatClient, client),
                cover_image_url="https://example.com/cover.jpg",
                **kwargs,
            )

        assert push(preview=True)["preview"]
        assert calls == []
        with pytest.raises(DraftReviewBlocked) as missing:
            push()
        session.commit()
        assert missing.value.report["status"] == "failed"
        assert calls == [["1"], ["1"]]
        assert client.cover_uploads == 0

        mode = "block"
        with pytest.raises(DraftReviewBlocked) as blocked:
            push()
        session.commit()
        assert blocked.value.report["status"] == "blocked"
        assert blocked.value.report["checked_count"] == 2
        assert blocked.value.report["blocking_count"] == 1
        assert blocked.value.report["dismissed_count"] == 1
        assert blocked.value.report["issues"][0]["evidence"][0]["url"] == raw.url
        assert client.cover_uploads == 0 and not client.added

        mode = "warning"
        report = push(review_only=True)
        session.commit()
        assert report["status"] == "warnings"
        assert len(report["edits"]) == int(review_mode == "auto_edit")
        assert not client.added
        before_retry = calls.copy()
        with pytest.raises(RuntimeError, match="封面图片"):
            push()
        session.commit()
        assert calls == before_retry
        before_retry = calls.copy()
        monkeypatch.setattr(
            "club_news.wechat.publisher._download_image",
            lambda url: (b"img", "cover.jpg", "image/jpeg"),
        )
        result = push()
        if review_mode == "enforce":
            assert result["review_artifact_id"] == report["artifact_id"]
        else:
            assert result["review_status"] == "warnings"
            assert result["copyedit_count"] == 1
        assert calls == before_retry
        assert client.cover_uploads == len(client.added) == 1
        assert "国米2比0取胜。" in client.added[0]["content"]
        expected = "首段。" if review_mode == "auto_edit" else "第一段。"
        assert expected in client.added[0]["content"]
        assert story.body.startswith("第一段。")
        assert push()["reused"] and len(client.added) == 1
        history = list_draft_reviews(session, edition.id)
        expected_statuses = ["warnings", "blocked", "failed"]
        if review_mode == "auto_edit":
            expected_statuses.insert(0, "warnings")
        assert [entry["status"] for entry in history] == expected_statuses
        assert history[int(review_mode == "auto_edit")]["artifact_id"] == report["artifact_id"]


def test_automatic_repair_keeps_dated_gallery_at_its_paragraph(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    body = "2000年11月29日, 措辞生硬。\n\n第二段。"
    story = {"story_id": "s", "title": "生日", "body": body}
    spec = {
        "modules": [
            {
                "items": [story],
                "render_hints": {
                    "body_media": {
                        "s": [
                            {"url": "https://example.com/photo.jpg", "anchor_date": "2000-11-29"},
                        ]
                    }
                },
            }
        ]
    }
    items: list[dict[str, Any]] = [
        {"id": "1", **story, "evidence": {"S1": {"body": body}}},
        {"id": "card"},
    ]
    issue = {
        "item_id": "1",
        "location": "body",
        "category": "style",
        "severity": "warning",
        "excerpt": "措辞生硬",
        "evidence_ids": ["S1"],
    }
    replacement = "表达自然"

    def model(*_args: Any) -> dict[str, Any]:
        return {
            "verdicts": [
                {"id": "0", "confirmed": True, "replacement": replacement, "reason": "原文支持"}
            ]
        }

    monkeypatch.setattr("club_news.wechat.review.request_review_json", model)
    connection = OpenAICompatAIConfig(model="qc", base_url="https://example.com", api_key_env="KEY")

    def repairs() -> list[dict[str, Any]]:
        return _confirm_copyedits(
            connection,
            PromptConfig(system_prompt="repair"),
            spec,
            items,
            [issue],
            {"title": "生日", "digest": "摘要"},
        )

    assert repairs()[0]["after"] == replacement
    replacement = "表达自然。\n\n衔接更清楚"
    assert repairs()[0]["after"] == replacement
    issue.update(category="fact", excerpt="2000年11月29日")
    replacement = "2000年11月30日"
    assert repairs() == []


def test_auto_repair_can_unify_foreign_name_without_changing_identity(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    story = {"story_id": "s", "title": "采访", "body": "Thuram 表现出色。"}
    spec = {"modules": [{"items": [story]}]}
    items: list[dict[str, Any]] = [
        {"id": "1", **story, "evidence": {"S1": {"body": "Thuram scored."}}},
        {"id": "card"},
    ]
    monkeypatch.setattr(
        "club_news.wechat.review.request_review_json",
        lambda *_args: {
            "verdicts": [
                {
                    "id": "0",
                    "confirmed": True,
                    "replacement": "图拉姆",
                    "reason": "同一人的中文译名",
                }
            ],
        },
    )
    result = _confirm_copyedits(
        OpenAICompatAIConfig(model="qc", base_url="https://example.com", api_key_env="KEY"),
        PromptConfig(system_prompt="repair"),
        spec,
        items,
        [
            {
                "item_id": "1",
                "location": "body",
                "category": "style",
                "severity": "warning",
                "excerpt": "Thuram",
                "replacement": "图拉姆",
                "evidence_ids": ["S1"],
            }
        ],
        {"title": "采访", "digest": "摘要"},
    )
    assert result[0]["before"] == "Thuram" and result[0]["after"] == "图拉姆"


@pytest.mark.parametrize(
    "outcome",
    ["passed", "card", "format", "history", "unrepairable", "invalid", "cycle", "cycle_draft"],
)
def test_auto_repairs_facts_and_title_then_rechecks_before_any_upload(
    tmp_db_url: str,
    tmp_config_dir: Path,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    outcome: str,
) -> None:
    draft_first = outcome == "cycle_draft"
    if draft_first:
        outcome = "cycle"
    bundle = load_config(tmp_config_dir)
    bundle.ai = AIConfig(
        connections={
            "qc": OpenAICompatAIConfig(
                model="qc", base_url="https://example.com/v1", api_key_env="QC_KEY"
            )
        },
        review_connection="qc",
        wechat_review="auto_edit",
    )
    for key, text in (
        (PROMPT_ID, "review"),
        (CONFIRM_PROMPT_ID, "confirm"),
        (COPYEDIT_PROMPT_ID, "repair"),
    ):
        bundle.prompts[key] = PromptConfig(system_prompt=text)
    client = _FakeClient()
    final_checked = False
    model_calls = 0
    phase = "initial"

    def model(_connection: Any, prompt: str, payload: str) -> dict[str, Any]:
        nonlocal final_checked, model_calls
        model_calls += 1
        request = json.loads(payload)
        if prompt == "confirm":
            return {
                "verdicts": [
                    {"id": key, "confirmed": True, "reason": "原文证实"}
                    for key in request["proposed_blockers"]
                ]
            }
        if prompt == "repair":
            if outcome == "invalid":
                return {"verdicts": []}
            verdicts = []
            for key, edit in request["proposed_edits"].items():
                after = {"斯托克城": "斯图加特", "厄斯蒂高存疑": "奥斯蒂高缺阵"}.get(
                    edit["before"], "斯托克城"
                )
                if edit["item_id"] == "card":
                    after = "热那亚伤停消息: 奥斯蒂高缺阵"
                elif edit["before"] == "措辞生硬":
                    after = "表达自然。\n\n衔接更清楚"
                verdicts.append(
                    {
                        "id": key,
                        "confirmed": (outcome != "unrepairable" or edit["before"] != "斯图加特")
                        and not (outcome == "history" and phase == "initial"),
                        "replacement": after,
                        "reason": "核对原文后修正译名及缺阵状态",
                    }
                )
            return {"verdicts": verdicts}
        checks = []
        for item in request["items"]:
            issues = []
            if item["id"] == "1":
                fields = [("body", "斯托克城"), ("title", "厄斯蒂高存疑")]
                if outcome == "history" and phase == "fresh":
                    fields = []
                if outcome in ("unrepairable", "cycle") and "斯图加特" in item["body"]:
                    fields.append(("body", "斯图加特"))
                for location, excerpt in fields:
                    if excerpt in item[location]:
                        issues.append(
                            {
                                "location": location,
                                "category": "fact",
                                "severity": "block",
                                "excerpt": excerpt,
                                "explanation": "对照原文修正",
                                "suggestion": "修正译名",
                                "evidence_ids": ["S1"],
                                "evidence_quote": "Stoccarda",
                            }
                        )
                if (
                    outcome == "format"
                    and "斯图加特" in item["body"]
                    and "措辞生硬" in item["body"]
                ):
                    issues.append(
                        {
                            "location": "body",
                            "category": "style",
                            "severity": "warning",
                            "excerpt": "措辞生硬",
                            "explanation": "需分段衔接",
                            "suggestion": "增加分段",
                            "evidence_ids": [],
                            "evidence_quote": "",
                        }
                    )
                if not any(issue["severity"] == "block" for issue in issues):
                    final_checked = True
            if (
                item["id"] == "card"
                and outcome in ("card", "format")
                and not item["share_title"].startswith("热那亚伤停消息")
            ):
                issues.append(
                    {
                        "location": "share_title",
                        "category": "headline",
                        "severity": "warning",
                        "excerpt": item["share_title"],
                        "explanation": "标题需调整",
                        "suggestion": "简明表述",
                        "evidence_ids": ["1"],
                        "evidence_quote": "",
                    }
                )
            checks.append({"id": item["id"], "issues": issues})
        return {"checks": checks}

    def download(_url: str) -> tuple[bytes, str, str]:
        if draft_first:
            assert not final_checked, "循环回退只能保留待复核稿"
        else:
            assert final_checked, "必须先复审修订后稿件才能开始上传"
        return b"img", "cover.jpg", "image/jpeg"

    monkeypatch.setattr("club_news.wechat.review.request_review_json", model)
    monkeypatch.setattr("club_news.wechat.publisher._download_image", download)
    with _session_factory(tmp_db_url)() as session:
        edition = _seed_edition(session)
        story = session.scalar(select(EditionItemRecord))
        assert story is not None
        story.story_id = "frozen-story"
        story.title = "热那亚: 厄斯蒂高存疑"
        original_body = "国米欧冠对阵斯托克城。" + ("\n\n措辞生硬" if outcome == "format" else "")
        story.body = original_body
        raw = NewsItemRecord(
            club_id="inter",
            source_id="official",
            source_type="webpage",
            external_id="new",
            title="Injury news",
            url="https://example.com/new",
            canonical_url="https://example.com/new",
            content="Inter contro Stoccarda. Non ci sarà Ostigard.",
            collected_at=utcnow(),
        )
        session.add(raw)
        session.flush()
        session.add(
            InputSnapshotRecord(
                id=edition.input_snapshot_id,
                club_id="inter",
                business_date=edition.business_date,
                scope_key="frozen-input",
                content_hash="frozen-input",
                payload={"items": [{"story_id": story.story_id, "member_ids": [raw.id]}]},
            )
        )
        session.commit()

        def push(**kwargs: Any) -> dict[str, Any]:
            return push_edition_draft(
                session,
                edition_id=edition.id,
                config=_base_config(draft_first=draft_first),
                config_root=tmp_config_dir,
                outputs_root=tmp_path,
                review_bundle=bundle,
                client=cast(WechatClient, client),
                cover_image_url="https://example.com/a.jpg",
                **kwargs,
            )

        if outcome == "history":
            initial = push(review_only=True)
            session.commit()
            assert initial["status"] == "blocked" and not initial["edits"]
            phase = "fresh"
            bundle.prompts[COPYEDIT_PROMPT_ID].version = "2"
        if draft_first:
            result = push()
            assert result["needs_review"] and "循环" in result["review_reason"]
            assert client.added[0]["title"].startswith("【待复核】")
            assert "斯图加特" in client.added[0]["content"]
            assert len(client.added) == 1 and story.body == original_body
            return
        if outcome not in ("passed", "card", "format", "history"):
            expected_error = RuntimeError if outcome == "cycle" else DraftReviewBlocked
            with pytest.raises(expected_error):
                push()
            assert not client.added and client.cover_uploads == 0
            assert story.body == original_body
            return
        result = push()
        expected_edits = {"card": 3, "format": 4}.get(outcome, 2)
        assert result["review_status"] == "passed" and result["copyedit_count"] == expected_edits
        assert len(client.added) == client.cover_uploads == 1
        assert "斯图加特" in client.added[0]["content"]
        assert "斯托克城" not in client.added[0]["content"]
        assert "奥斯蒂高缺阵" in client.added[0]["title"]
        assert "厄斯蒂高存疑" in story.title
        assert story.body == original_body
        publication = session.scalar(select(PublicationRecord))
        assert publication is not None
        assert len(publication.payload["applied_edits"]) == expected_edits
        artifact = json.loads(Path(publication.payload["reviewed_spec_path"]).read_text("utf-8"))
        assert artifact["edition"]["modules"][0]["items"][0]["body"].startswith(
            "国米欧冠对阵斯图加特。"
        )
        if outcome == "format":
            assert "衔接更清楚" in client.added[0]["content"]
            assert client.added[0]["title"].startswith("热那亚伤停消息")
        before_retry = model_calls
        preview = push(preview=True)
        assert preview["preview_path"] == result["preview_path"]
        assert preview["title"] == result["title"]
        assert model_calls == before_retry
        assert push()["reused"] and model_calls == before_retry and len(client.added) == 1
        expected_history = ["passed", "blocked"]
        if outcome == "history":
            expected_history.append("blocked")
        elif outcome == "format":
            expected_history.insert(1, "warnings")
        assert [r["status"] for r in list_draft_reviews(session, edition.id)] == expected_history


def _auto_review_bundle(config_dir: Path) -> ConfigBundle:
    bundle = load_config(config_dir)
    bundle.ai = AIConfig(
        connections={
            "qc": OpenAICompatAIConfig(
                model="qc",
                base_url="https://example.com",
                api_key_env="KEY",
            )
        },
        review_connection="qc",
        wechat_review="auto_edit",
    )
    for key, value in (
        (PROMPT_ID, "review"),
        (CONFIRM_PROMPT_ID, "confirm"),
        (COPYEDIT_PROMPT_ID, "repair"),
    ):
        bundle.prompts[key] = PromptConfig(system_prompt=value)
    return bundle


def _seed_review_input(session: Session, body: str) -> EditionRunRecord:
    edition = _seed_edition(session)
    item = session.scalar(select(EditionItemRecord))
    assert item is not None
    item.story_id = "frozen-progress"
    item.title = "国米取胜;国米取胜"
    item.body = body
    source = NewsItemRecord(
        club_id="inter",
        source_id="official",
        source_type="webpage",
        external_id="progress",
        title="Source",
        url="https://example.com/progress",
        canonical_url="https://example.com/progress",
        content="正甲 正乙 正丙 正丁",
        collected_at=utcnow(),
    )
    session.add(source)
    session.flush()
    session.add(
        InputSnapshotRecord(
            id=edition.input_snapshot_id,
            club_id="inter",
            business_date=edition.business_date,
            scope_key="progress",
            content_hash="progress",
            payload={"items": [{"story_id": item.story_id, "member_ids": [source.id]}]},
        )
    )
    session.commit()
    return edition


def test_share_repair_retries_when_replacement_repeats_surrounding_context(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    calls = 0

    def model(_connection: Any, prompt: str, _payload: str) -> dict[str, Any]:
        nonlocal calls
        calls += 1
        if calls == 2:
            assert "不得重述其前后的内容" in prompt
        return {
            "verdicts": [
                {
                    "id": "0",
                    "confirmed": True,
                    "reason": "删除摘要中的重复信息",
                    "replacement": "甲球员续约谈判正在推进;乙球员伤情有待观察"
                    if calls == 1
                    else "乙球员伤情有待观察",
                }
            ]
        }

    monkeypatch.setattr("club_news.wechat.review.request_review_json", model)
    edits = _confirm_copyedits(
        OpenAICompatAIConfig(model="qc", base_url="https://example.com", api_key_env="KEY"),
        PromptConfig(system_prompt="repair"),
        {"modules": []},
        [{"id": "card"}],
        [
            {
                "item_id": "card",
                "location": "digest",
                "category": "duplicate",
                "severity": "warning",
                "excerpt": "乙球员伤情有待观察;乙球员伤情有待观察",
                "evidence_ids": [],
                "replacement": None,
            }
        ],
        {
            "title": "新闻",
            "digest": "甲球员续约谈判正在推进;乙球员伤情有待观察;乙球员伤情有待观察",
        },
    )
    assert calls == 2 and edits[0]["after"] == "乙球员伤情有待观察"


@pytest.mark.parametrize("tail", ["duplicate", "fact"])
def test_three_rounds_do_not_block_confirmed_tail_repairs(
    tmp_db_url: str,
    tmp_config_dir: Path,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    tail: str,
) -> None:
    bundle = _auto_review_bundle(tmp_config_dir)
    client = _FakeClient()
    approved: set[str] = set()
    model_rounds = 0

    def model(_connection: Any, prompt: str, payload: str) -> dict[str, Any]:
        nonlocal model_rounds
        data = json.loads(payload)
        if prompt == "confirm":
            return {
                "verdicts": [
                    {"id": key, "confirmed": True, "reason": "原文明确"}
                    for key in data["proposed_blockers"]
                ]
            }
        if prompt == "repair":
            result = []
            for key, edit in data["proposed_edits"].items():
                approved.add(edit["before"])
                result.append(
                    {
                        "id": key,
                        "confirmed": True,
                        "replacement": ""
                        if edit["item_id"] == "card"
                        else edit["before"].replace("错", "正"),
                        "reason": "按原文修正或删除同字段重复部分",
                    }
                )
            return {"verdicts": result}
        checks = []
        for item in data["items"]:
            issues = []
            if item["id"] == "1":
                model_rounds += 1
                wrong = next(
                    (word for word in ("错甲", "错乙", "错丙", "错丁") if word in item["body"]),
                    None,
                )
                if wrong:
                    issues.append(
                        {
                            "location": "body",
                            "category": "fact",
                            "severity": "block",
                            "excerpt": wrong,
                            "explanation": "原文不同",
                            "suggestion": "按原文改正",
                            "evidence_ids": ["S1"],
                            "evidence_quote": wrong.replace("错", "正"),
                        }
                    )
            elif tail == "duplicate" and model_rounds >= 4:
                issues.append(
                    {
                        "location": "digest",
                        "category": "duplicate",
                        "severity": "warning",
                        "excerpt": ";国米取胜",
                        "explanation": "摘要内部重复",
                        "suggestion": "删除重复部分",
                        "replacement": "",
                        "evidence_ids": ["1"],
                        "evidence_quote": "",
                    }
                )
            checks.append({"id": item["id"], "issues": issues})
        return {"checks": checks}

    monkeypatch.setattr("club_news.wechat.review.request_review_json", model)
    monkeypatch.setattr(
        "club_news.wechat.publisher._download_image",
        lambda _url: (b"img", "cover.jpg", "image/jpeg"),
    )
    with _session_factory(tmp_db_url)() as session:
        edition = _seed_review_input(
            session, "错甲 错乙 错丙" + (" 错丁" if tail == "fact" else "")
        )
        result = push_edition_draft(
            session,
            edition_id=edition.id,
            config=_base_config(),
            config_root=tmp_config_dir,
            outputs_root=tmp_path,
            review_bundle=bundle,
            client=cast(WechatClient, client),
            cover_image_url="https://example.com/cover.jpg",
        )
        assert model_rounds == 4 and result["review_status"] == "passed"
        assert result["copyedit_count"] == 4 and len(client.added) == 1
        assert all(
            word not in client.added[0]["content"] for word in ("错甲", "错乙", "错丙", "错丁")
        )
        if tail == "duplicate":
            assert client.added[0]["digest"] == "国米取胜" and ";国米取胜" in approved
        report = list_draft_reviews(session, edition.id)[0]
        assert report["verification_method"] == "whole_review_plus_independently_confirmed_repairs"
        assert report["confirmed_repairs"] and report["blocking_count"] == 0


@pytest.mark.parametrize("failure", ["review", "repair", "wechat"])
def test_retry_resumes_saved_revision_in_new_session(
    tmp_db_url: str,
    tmp_config_dir: Path,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    failure: str,
) -> None:
    bundle = _auto_review_bundle(tmp_config_dir)
    factory = _session_factory(tmp_db_url)
    bodies: list[str] = []
    failed = False

    def model(_connection: Any, prompt: str, payload: str) -> dict[str, Any]:
        nonlocal failed
        data = json.loads(payload)
        if prompt in ("confirm", "repair"):
            if prompt == "repair" and failure == "repair" and not failed:
                failed = True
                raise RuntimeError("修订确认连接中断")
            key = "proposed_blockers" if prompt == "confirm" else "proposed_edits"
            return {
                "verdicts": [
                    {
                        "id": k,
                        "confirmed": True,
                        "reason": "原文明确",
                        **({"replacement": "正甲"} if prompt == "repair" else {}),
                    }
                    for k in data[key]
                ]
            }
        checks = []
        for item in data["items"]:
            issues = []
            if item["id"] == "1":
                bodies.append(item["body"])
                if item["body"] == "正甲" and failure == "review" and not failed:
                    failed = True
                    raise RuntimeError("模型连接中断")
                if item["body"] == "错甲":
                    issues.append(
                        {
                            "location": "body",
                            "category": "fact",
                            "severity": "block",
                            "excerpt": "错甲",
                            "explanation": "与原文不符",
                            "suggestion": "修正",
                            "evidence_ids": ["S1"],
                            "evidence_quote": "正甲",
                        }
                    )
            checks.append({"id": item["id"], "issues": issues})
        return {"checks": checks}

    monkeypatch.setattr("club_news.wechat.review.request_review_json", model)
    monkeypatch.setattr(
        "club_news.wechat.publisher._download_image",
        lambda _url: (b"img", "cover.jpg", "image/jpeg"),
    )
    broken = _FakeClient()
    if failure == "wechat":

        def reject(*_args: Any) -> Any:
            raise WechatApiError("invalid ip", errcode=40164)

        monkeypatch.setattr(broken, "upload_thumb_image", reject)

    def push(session: Session, eid: str, client: _FakeClient) -> dict[str, Any]:
        return push_edition_draft(
            session,
            edition_id=eid,
            config=_base_config(),
            config_root=tmp_config_dir,
            outputs_root=tmp_path,
            review_bundle=bundle,
            client=cast(WechatClient, client),
            cover_image_url="https://example.com/cover.jpg",
        )

    with factory() as session:
        edition = _seed_review_input(session, "错甲")
        eid = edition.id
        with pytest.raises((DraftReviewBlocked, WechatApiError)):
            push(session, eid, broken)
        session.commit()
    before_retry = len(bodies)
    good = _FakeClient()
    with factory() as session:
        result = push(session, eid, good)
        assert result["review_status"] == "passed" and result["copyedit_count"] == 1
        assert "正甲" in good.added[0]["content"]
        original = session.scalar(select(EditionItemRecord))
        assert original is not None and original.body == "错甲"
        assert bodies.count("错甲") == 1
        if failure == "wechat":
            assert len(bodies) == before_retry, "微信重试应直接复用已完成的审核修订"
