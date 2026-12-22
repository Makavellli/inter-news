"""冻结稿投递故障、远端对账、重启补偿及备用审稿的业务回归。"""

from __future__ import annotations

import json
from datetime import timedelta
from pathlib import Path
from typing import Any, cast

import httpx
import pytest
from sqlalchemy import select

from club_news.config.loader import load_config
from club_news.storage.models import OperationRequestRecord, PublicationRecord, utcnow
from club_news.web.services import ConsoleService
from club_news.wechat.client import WechatApiError, WechatClient
from club_news.wechat.delivery import (
    DeliveryMismatch,
    DeliveryPending,
    article_signature,
    reconcile_uncertain,
    save_manifest,
)
from club_news.wechat.publisher import (
    _claim_submission,
    _resolve_cover_media_id,
    _upload_inline_images,
    publish_edition_draft,
    push_edition_draft,
)
from club_news.wechat.review import (
    DraftReviewBlocked,
    _repair_batches,
    _review_batch,
    list_draft_reviews,
)
from tests.test_wechat import _base_config, _FakeClient, _seed_edition, _session_factory
from tests.test_wechat_review import _auto_review_bundle, _seed_review_input


@pytest.mark.parametrize(
    "failure", ["before_create", "after_create", "readback", "permanent", "account"]
)
def test_delivery_worker_recovers_exact_edition_without_duplicate_creation(
    tmp_db_url: str,
    tmp_config_dir: Path,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    failure: str,
) -> None:
    factory = _session_factory(tmp_db_url)
    bundle = load_config(tmp_config_dir)
    bundle.wechat = _base_config(cover_image_url="https://example.com/cover.jpg")
    client = _FakeClient()
    now = utcnow()
    clock = {"now": now}
    for module in ("delivery", "recovery"):
        monkeypatch.setattr(f"club_news.wechat.{module}.utcnow", lambda: clock["now"])
    monkeypatch.setattr("club_news.web.services.utcnow", lambda: clock["now"])
    monkeypatch.setattr(
        "club_news.wechat.publisher._download_image",
        lambda _url: (b"image", "cover.jpg", "image/jpeg"),
    )
    monkeypatch.setattr("club_news.wechat.publisher.WechatClient", lambda _config: client)
    monkeypatch.setattr("club_news.web.services.WechatClient", lambda _config: client)
    service = ConsoleService(
        config_dir=tmp_config_dir,
        session_factory=factory,
        outputs_root=tmp_path,
        database_url=tmp_db_url,
    )
    monkeypatch.setattr(service, "bundle", lambda: bundle)
    with factory() as session:
        eid = _seed_edition(session).id
        session.commit()
    add, get = client.add_draft, client.get_draft
    failures = 0

    def submit(article: dict[str, Any]) -> str:
        nonlocal failures
        if failures == 0 and failure != "readback":
            failures += 1
            if failure == "after_create":
                add(article)
            raise WechatApiError(
                "network interrupted", errcode=40164 if failure == "permanent" else None
            )
        return add(article)

    def read(media_id: str) -> dict[str, Any]:
        nonlocal failures
        if failure == "readback" and failures == 0:
            failures += 1
            raise WechatApiError("readback connection interrupted")
        return get(media_id)

    monkeypatch.setattr(client, "add_draft", submit)
    monkeypatch.setattr(client, "get_draft", read)
    with factory() as session, pytest.raises(WechatApiError):
        push_edition_draft(
            session,
            edition_id=eid,
            config=bundle.wechat,
            config_root=tmp_config_dir,
            outputs_root=tmp_path,
            review_bundle=bundle,
        )
    with factory() as session:
        task = session.scalar(select(OperationRequestRecord))
        assert task is not None and task.parameters["edition_id"] == eid
        task_id = task.id
        assert task.result["recovery"]["attempts"] == 0
        if failure == "permanent":
            assert task.status == "failed" and task.result["recovery"]["needs_attention"]
            assert service.next_queued_operation() is None
            return
        assert task.status == "queued" and service.next_queued_operation() is None
    # 服务重启后等待时间仍生效, 不重复采集、不重新翻译。
    assert service.recover_running_operations() == 0
    clock["now"] += timedelta(seconds=61)
    if failure == "account":
        client.account_fingerprint = "different-account"
    service.execute_operation(task_id)
    if failure == "before_create":
        with factory() as session:
            task = session.get(OperationRequestRecord, task_id)
            assert task is not None and task.status == "queued"
            assert task.result["recovery"]["attempts"] == 1
        assert not client.added, "首次缺失不能立即重新创建草稿"
        clock["now"] += timedelta(seconds=181)
        service.execute_operation(task_id)
    with factory() as session:
        task = session.get(OperationRequestRecord, task_id)
        record = session.scalar(select(PublicationRecord))
        assert task is not None and record is not None
        if failure == "account":
            assert task.status == "failed" and task.result["recovery"]["needs_attention"]
            assert not client.added
        else:
            assert task.status == "success" and record.status == "pushed"
            assert record.payload["delivery_verification"]["passed"]
            assert not task.result["recovery"]["needs_attention"]
            assert len(client.added) == 1
            assert service.next_queued_operation() is None


@pytest.mark.parametrize("failure", ["mismatch", "missing_receipt"])
def test_readback_mismatch_preserves_receipt_and_requests_attention(
    tmp_db_url: str,
    tmp_config_dir: Path,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    failure: str,
) -> None:
    factory = _session_factory(tmp_db_url)
    client = _FakeClient()
    monkeypatch.setattr(
        "club_news.wechat.publisher._download_image",
        lambda _url: (b"image", "cover.jpg", "image/jpeg"),
    )
    monkeypatch.setattr(
        client,
        "get_draft",
        lambda _id: {"news_item": [{"title": "被改动", "digest": "", "content": "正文丢失"}]},
    )
    if failure == "missing_receipt":

        def gone(_media_id: str) -> dict[str, Any]:
            raise WechatApiError("invalid media_id", errcode=40007)

        monkeypatch.setattr(client, "get_draft", gone)
    with factory() as session:
        eid = _seed_edition(session).id
        session.commit()
        for _ in range(2):
            with pytest.raises(DeliveryMismatch):
                push_edition_draft(
                    session,
                    edition_id=eid,
                    config=_base_config(cover_image_url="https://example.com/c.jpg"),
                    config_root=tmp_config_dir,
                    outputs_root=tmp_path,
                    client=cast(WechatClient, client),
                )
        record = session.scalar(select(PublicationRecord))
        assert record is not None and record.status == "verify_failed" and record.external_id
        assert not record.payload["delivery_verification"]["passed"]
        task = session.scalar(select(OperationRequestRecord))
        assert (
            task is not None
            and task.status == "failed"
            and task.result["recovery"]["needs_attention"]
        )
        assert len(client.added) == 1


def test_verification_checks_text_image_identity_and_order() -> None:
    article = {
        "title": "新闻",
        "digest": "摘要",
        "content": '<p>甲 &amp; 乙</p><img src="http://mmbiz.qpic.cn/a/0?from=appmsg"><p>丙</p>',
    }
    normalized = {
        **article,
        "content": '<p>甲 &amp; 乙</p><img data-src="https://mmbiz.qpic.cn/a/640?wx_fmt=png"><p>丙</p>',
    }
    assert article_signature(article) == article_signature(normalized)
    assert article_signature(article) != article_signature(
        {**article, "content": '<p>甲 &amp; 乙丙</p><img src="http://mmbiz.qpic.cn/a/0">'}
    )
    assert article_signature(article) != article_signature(
        {**article, "content": article["content"].replace("/a/", "/other/")}
    )


def test_crash_before_model_or_upload_keeps_a_durable_recovery_intent(
    tmp_db_url: str,
    tmp_config_dir: Path,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    factory = _session_factory(tmp_db_url)
    bundle = load_config(tmp_config_dir)
    client = _FakeClient()
    clock = {"now": utcnow()}
    monkeypatch.setattr("club_news.wechat.recovery.utcnow", lambda: clock["now"])
    monkeypatch.setattr("club_news.web.services.utcnow", lambda: clock["now"])
    monkeypatch.setattr("club_news.wechat.publisher.WechatClient", lambda _cfg: client)
    with factory() as session:
        eid = _seed_edition(session).id
        session.commit()
        with monkeypatch.context() as crash:

            def stopped(*_args: Any, **_kwargs: Any) -> Any:
                raise KeyboardInterrupt("模拟进程在审稿前中断")

            crash.setattr("club_news.wechat.publisher._push_edition_draft_once", stopped)
            with pytest.raises(KeyboardInterrupt):
                push_edition_draft(
                    session,
                    edition_id=eid,
                    config=bundle.wechat,
                    config_root=tmp_config_dir,
                    outputs_root=tmp_path,
                    review_bundle=bundle,
                )
    service = ConsoleService(
        config_dir=tmp_config_dir,
        session_factory=factory,
        outputs_root=tmp_path,
        database_url=tmp_db_url,
    )
    monkeypatch.setattr(service, "bundle", lambda: bundle)
    assert service.next_queued_operation() is None
    with factory() as session:
        task = session.scalar(select(OperationRequestRecord))
        assert task is not None and task.status == "queued"
        assert task.result["recovery"]["in_progress"] and task.result["recovery"]["attempts"] == 0
        task_id = task.id
    clock["now"] += timedelta(minutes=bundle.app.job.max_runtime_minutes + 1)
    assert service.next_queued_operation() == task_id


def test_submission_claim_is_atomic_across_sessions(tmp_db_url: str) -> None:
    factory = _session_factory(tmp_db_url)
    with factory() as first, factory() as second:
        assert _claim_submission(first, "inter", "2026-12-05", "edition", {"title": "original"})
        first.commit()
        assert not _claim_submission(
            second, "inter", "2026-12-05", "edition", {"title": "duplicate"}
        )
        second.commit()
        record = second.scalar(select(PublicationRecord))
        assert (
            record is not None
            and record.payload["title"] == "original"
            and record.attempt_count == 1
        )


def test_repair_budget_counts_serialized_proposals(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr("club_news.wechat.review.MAX_BATCH_CHARS", 500)
    items = [{"id": "1", "body": "a" * 200}, {"id": "card"}]
    edits: dict[str, Any] = {
        str(i): {"item_id": "1", "issue": {"explanation": "b" * n}}
        for i, n in enumerate([150, 150, 600])
    }
    batches = _repair_batches(items, edits)
    assert [list(batch) for batch, _ in batches] == [["0"], ["1"]]
    for _, payload in batches:
        assert len(payload) <= 500 and json.loads(payload)["items"] == [items[0]]
    assert edits["2"]["issue"]["repair_rejected"] == "input_budget"


def test_cover_replaces_bad_file_but_propagates_ip_rejection(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(
        "club_news.wechat.publisher._download_image", lambda url: (b"image", url, "image/jpeg")
    )
    client = _FakeClient()
    upload = client.upload_thumb_image

    def send(content: bytes, filename: str, content_type: str) -> Any:
        if filename != "good":
            raise WechatApiError("rejected", errcode=int(filename))
        return upload(content, filename, content_type)

    monkeypatch.setattr(client, "upload_thumb_image", send)
    assert _resolve_cover_media_id(cast(WechatClient, client), ["40005", "good"]) == "thumb-media-1"
    with pytest.raises(WechatApiError) as error:
        _resolve_cover_media_id(cast(WechatClient, client), ["40164", "good"])
    assert error.value.errcode == 40164


def test_omit_only_unavailable_photo(monkeypatch: pytest.MonkeyPatch) -> None:
    failed = "https://example.com/missing.jpg?a=1&b=2"
    good = "https://example.com/good.jpg"
    source = '<img src="https://example.com/missing.jpg?a=1&amp;b=2" alt="news">'
    markup = f'甲{source}乙<img src="{good}">丙'

    def download(url: str) -> tuple[bytes, str, str]:
        if url == failed:
            raise httpx.ConnectError("offline")
        return b"image", "a.jpg", "image/jpeg"

    class Client(_FakeClient):
        def upload_inline_image(self, *_args: Any) -> str:
            return "https://mmbiz.qpic.cn/a/0"

    monkeypatch.setattr("club_news.wechat.publisher._download_image", download)
    omitted: list[dict[str, str]] = []
    output = _upload_inline_images(
        markup,
        {},
        cast(WechatClient, Client()),
        required_urls={failed, good},
        omissions=omitted,
        draft_first=True,
    )
    assert output == '甲乙<img src="https://mmbiz.qpic.cn/a/0">丙'
    assert [item["url"] for item in omitted] == [failed]


@pytest.mark.parametrize("all_down", [False, True])
def test_ordered_fallback_and_draft_only_recovery(
    tmp_db_url: str,
    tmp_config_dir: Path,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    all_down: bool,
) -> None:
    bundle = _auto_review_bundle(tmp_config_dir)
    for name in ("first", "second", "last"):
        bundle.ai.connections[name] = bundle.ai.connections["qc"].model_copy(update={"model": name})
    bundle.ai.review_fallback_connection = "first"
    bundle.ai.review_additional_fallbacks = ["second", "last"]
    calls = []

    def model(connection: Any, prompt: str, payload: str) -> dict[str, Any]:
        calls.append(connection.model)
        if all_down or connection.model != "second":
            raise RuntimeError("timeout")
        return {"checks": [{"id": i["id"], "issues": []} for i in json.loads(payload)["items"]]}

    monkeypatch.setattr("club_news.wechat.review.request_review_json", model)
    monkeypatch.setattr(
        "club_news.wechat.publisher._download_image", lambda url: (b"image", "a.jpg", "image/jpeg")
    )
    client = _FakeClient()
    with _session_factory(tmp_db_url)() as session:
        eid = _seed_review_input(session, "正文").id

        def push() -> dict[str, Any]:
            return push_edition_draft(
                session,
                edition_id=eid,
                config=_base_config(cover_image_url="https://example.com/a.jpg", draft_first=True),
                config_root=tmp_config_dir,
                outputs_root=tmp_path,
                review_bundle=bundle,
                client=cast(WechatClient, client),
            )

        result = push()
        assert result["needs_review"] is all_down
        assert push()["reused"] and len(client.added) == 1
        report = list_draft_reviews(session, eid)[0]
        if all_down:
            assert calls == ["qc", "first", "second", "last", "qc"]
            assert result["review_status"] == "failed" and result["title"].startswith("【待复核】")
            with pytest.raises(RuntimeError, match="待复核"):
                publish_edition_draft(
                    session,
                    edition_id=eid,
                    config=_base_config(publish_mode="manual"),
                    client=cast(WechatClient, client),
                )
        else:
            assert calls == ["qc", "first", "second", "second"]
            assert report["model_connection"] == "second" and len(report["model_attempts"]) == 3


def test_primary_model_failure_uses_configured_backup_and_keeps_both_reviews(
    tmp_db_url: str,
    tmp_config_dir: Path,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    bundle = _auto_review_bundle(tmp_config_dir)
    bundle.ai.connections["backup"] = bundle.ai.connections["qc"].model_copy(
        update={"model": "backup"}
    )
    bundle.ai.review_fallback_connection = "backup"
    calls: list[str] = []

    def model(connection: Any, _prompt: str, payload: str) -> dict[str, Any]:
        calls.append(connection.model)
        if connection.model != "backup":
            raise RuntimeError("模型 API 调用失败 (HTTP 503)")
        return {"checks": [{"id": i["id"], "issues": []} for i in json.loads(payload)["items"]]}

    monkeypatch.setattr("club_news.wechat.review.request_review_json", model)
    monkeypatch.setattr(
        "club_news.wechat.publisher._download_image",
        lambda _url: (b"image", "cover.jpg", "image/jpeg"),
    )
    client = _FakeClient()
    with _session_factory(tmp_db_url)() as session:
        eid = _seed_review_input(session, "正文").id
        result = push_edition_draft(
            session,
            edition_id=eid,
            config=_base_config(cover_image_url="https://example.com/c.jpg"),
            config_root=tmp_config_dir,
            outputs_root=tmp_path,
            review_bundle=bundle,
            client=cast(WechatClient, client),
        )
        assert result["review_status"] == "passed" and len(client.added) == 1
        reports = list_draft_reviews(session, eid)
        assert any(r["model"] == "qc" and r["status"] == "failed" for r in reports)
        assert reports[0]["model_role"] == "fallback" and reports[0]["fallback_from"]
        assert reports[0]["model_attempts"] and calls.count("backup") == 2


def test_invalid_quote_splits_batch_without_waiving_evidence(
    tmp_config_dir: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    calls = []
    batch = [
        {"id": i, "body": "错甲", "evidence": {"S1": {"title": "原文", "body": "正甲"}}}
        for i in ("1", "2")
    ]

    def model(connection: Any, prompt: str, payload: str) -> dict[str, Any]:
        items = json.loads(payload)["items"]
        calls.append([item["id"] for item in items])
        if len(calls) == 2:
            assert "稿件 1" in prompt
        issue = {
            "location": "body",
            "category": "fact",
            "severity": "block",
            "excerpt": "错甲",
            "explanation": "不符",
            "suggestion": "修正",
            "evidence_ids": ["S1"],
            "evidence_quote": "错引" if len(items) > 1 else "正甲",
        }
        return {"checks": [{"id": i["id"], "issues": [issue]} for i in items]}

    monkeypatch.setattr("club_news.wechat.review.request_review_json", model)
    issues = _review_batch(
        _auto_review_bundle(tmp_config_dir).ai.connections["qc"], "review", batch
    )
    assert calls == [["1", "2"], ["1", "2"], ["1"], ["2"]]
    assert [(i["item_id"], i["evidence_quote"]) for i in issues] == [("1", "正甲"), ("2", "正甲")]


@pytest.mark.parametrize("backup_fails", [False, True])
def test_review_resumes_at_failed_card(
    tmp_db_url: str,
    tmp_config_dir: Path,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    backup_fails: bool,
) -> None:
    bundle = _auto_review_bundle(tmp_config_dir)
    bundle.ai.connections["backup"] = bundle.ai.connections["qc"].model_copy(
        update={"model": "backup"}
    )
    bundle.ai.review_fallback_connection = "backup"
    calls = []

    def model(connection: Any, prompt: str, payload: str) -> dict[str, Any]:
        item = json.loads(payload)["items"][0]["id"]
        calls.append((connection.model, item))
        if len(calls) == 2 or (backup_fails and connection.model == "backup"):
            raise RuntimeError("APITimeoutError")
        return {"checks": [{"id": item, "issues": []}]}

    monkeypatch.setattr("club_news.wechat.review.request_review_json", model)
    monkeypatch.setattr(
        "club_news.wechat.publisher._download_image",
        lambda _url: (b"image", "cover.jpg", "image/jpeg"),
    )
    client = _FakeClient()
    with _session_factory(tmp_db_url)() as session:
        eid = _seed_review_input(session, "正文").id
        push_edition_draft(
            session,
            edition_id=eid,
            config=_base_config(cover_image_url="https://example.com/c.jpg"),
            config_root=tmp_config_dir,
            outputs_root=tmp_path,
            review_bundle=bundle,
            client=cast(WechatClient, client),
        )
        report = list_draft_reviews(session, eid)[0]
        assert calls == [("qc", "1"), ("qc", "card"), ("backup", "card")] + (
            [("qc", "card")] if backup_fails else []
        )
        assert report["batch_models"] == ["qc", "qc" if backup_fails else "backup"]
        assert len(report["model_attempts"]) == (3 if backup_fails else 2)
        assert report["checked_count"] == 2 and len(client.added) == 1


def test_recovery_budget_survives_restart_and_notifies_after_exhaustion(
    tmp_db_url: str,
    tmp_config_dir: Path,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    factory = _session_factory(tmp_db_url)
    bundle = load_config(tmp_config_dir)
    bundle.wechat = _base_config(
        cover_image_url="https://example.com/c.jpg", recovery_delays_seconds=[1, 2]
    )
    client = _FakeClient()
    clock = {"now": utcnow()}
    attempts = 0

    def unavailable(*_args: Any) -> Any:
        nonlocal attempts
        attempts += 1
        raise WechatApiError("connection timeout")

    monkeypatch.setattr(client, "upload_thumb_image", unavailable)
    monkeypatch.setattr("club_news.wechat.publisher.WechatClient", lambda _cfg: client)
    monkeypatch.setattr("club_news.web.services.WechatClient", lambda _cfg: client)
    monkeypatch.setattr(
        "club_news.wechat.publisher._download_image",
        lambda _url: (b"image", "cover.jpg", "image/jpeg"),
    )
    monkeypatch.setattr("club_news.wechat.recovery.utcnow", lambda: clock["now"])
    monkeypatch.setattr("club_news.web.services.utcnow", lambda: clock["now"])
    with factory() as session:
        eid = _seed_edition(session).id
        session.commit()
        with pytest.raises(WechatApiError):
            push_edition_draft(
                session,
                edition_id=eid,
                config=bundle.wechat,
                config_root=tmp_config_dir,
                outputs_root=tmp_path,
                review_bundle=bundle,
            )
        task = session.scalar(select(OperationRequestRecord))
        assert task is not None
        task_id = task.id
    for number in (1, 2):
        service = ConsoleService(
            config_dir=tmp_config_dir,
            session_factory=factory,
            outputs_root=tmp_path,
            database_url=tmp_db_url,
        )
        monkeypatch.setattr(service, "bundle", lambda: bundle)
        service.recover_running_operations()
        assert service.next_queued_operation() is None
        clock["now"] += timedelta(seconds=number + 1)
        assert service.next_queued_operation() == task_id
        service.execute_operation(task_id)
    with factory() as session:
        task = session.get(OperationRequestRecord, task_id)
        assert task is not None and task.status == "failed"
        assert task.result["recovery"]["attempts"] == 2
        assert task.result["recovery"]["needs_attention"]
    assert attempts == 3 and not client.added and service.next_queued_operation() is None
    assert service.dashboard("inter", "2026-08-22")["delivery_recovery"][0]["id"] == task_id


def test_content_block_does_not_switch_models_to_obtain_a_pass(
    tmp_db_url: str,
    tmp_config_dir: Path,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    bundle = _auto_review_bundle(tmp_config_dir)
    bundle.ai.connections["backup"] = bundle.ai.connections["qc"].model_copy(
        update={"model": "backup"}
    )
    bundle.ai.review_fallback_connection = "backup"

    def model(connection: Any, prompt: str, payload: str) -> dict[str, Any]:
        assert connection.model == "qc", "内容问题须修订, 不得换模型规避"
        data = json.loads(payload)
        if prompt in ("confirm", "repair"):
            key = "proposed_blockers" if prompt == "confirm" else "proposed_edits"
            return {
                "verdicts": [
                    {
                        "id": k,
                        "confirmed": prompt == "confirm",
                        "reason": "问题存在但暂未得到可执行修正",
                    }
                    for k in data[key]
                ]
            }
        return {
            "checks": [
                {
                    "id": i["id"],
                    "issues": [
                        {
                            "location": "body",
                            "category": "fact",
                            "severity": "block",
                            "excerpt": "错甲",
                            "explanation": "原文不符",
                            "suggestion": "按原文修正",
                            "evidence_ids": ["S1"],
                            "evidence_quote": "正甲",
                        }
                    ]
                    if i["id"] == "1"
                    else [],
                }
                for i in data["items"]
            ]
        }

    monkeypatch.setattr("club_news.wechat.review.request_review_json", model)
    client = _FakeClient()
    with _session_factory(tmp_db_url)() as session:
        eid = _seed_review_input(session, "错甲").id
        with pytest.raises(DraftReviewBlocked) as error:
            push_edition_draft(
                session,
                edition_id=eid,
                config=_base_config(),
                config_root=tmp_config_dir,
                outputs_root=tmp_path,
                review_bundle=bundle,
                client=cast(WechatClient, client),
            )
        assert error.value.report["status"] == "blocked" and not client.added
        monkeypatch.setattr(
            "club_news.wechat.publisher._download_image",
            lambda url: (b"image", "a.jpg", "image/jpeg"),
        )
        result = push_edition_draft(
            session,
            edition_id=eid,
            config=_base_config(cover_image_url="https://example.com/a.jpg", draft_first=True),
            config_root=tmp_config_dir,
            outputs_root=tmp_path,
            review_bundle=bundle,
            client=cast(WechatClient, client),
        )
        assert result["review_status"] == "blocked" and result["needs_review"]
        assert client.added[0]["title"].startswith("【待复核】")


@pytest.mark.parametrize("page_mode", ["second_page_match", "incomplete", "ambiguous"])
def test_reconciliation_requires_complete_pages_and_exact_content(
    tmp_db_url: str,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    page_mode: str,
) -> None:
    client = _FakeClient()
    article = {"title": "目标标题", "digest": "摘要", "content": "正文"}
    client.added.append(article)
    old = [
        {
            "media_id": f"old-{i}",
            "content": {"news_item": [{"title": "旧稿", "digest": "旧", "content": "旧"}]},
        }
        for i in range(20)
    ]
    pages: list[int] = []

    def listing(*, offset: int = 0, **_kwargs: Any) -> dict[str, Any]:
        pages.append(offset)
        if page_mode == "incomplete":
            return {"total_count": 1, "item": []}
        if page_mode == "ambiguous":
            return {
                "total_count": 1,
                "item": [
                    {
                        "media_id": "draft-media-1",
                        "content": {"news_item": [{**article, "content": "另一篇正文"}]},
                    }
                ],
            }
        return {
            "total_count": 21,
            "item": old
            if offset == 0
            else [{"media_id": "draft-media-1", "content": {"news_item": [article]}}],
        }

    monkeypatch.setattr(client, "list_drafts", listing)
    with _session_factory(tmp_db_url)() as session:
        row = PublicationRecord(
            club_id="inter",
            business_date="2026-12-05",
            edition_id="edition",
            channel_id="wechat",
            status="push_uncertain",
            payload={"delivery": save_manifest(tmp_path, "edition", article)},
        )
        session.add(row)
        session.commit()
        if page_mode == "second_page_match":
            assert reconcile_uncertain(session, row, cast(WechatClient, client), tmp_path, 60)
            assert (
                pages == [0, 20] and row.external_id == "draft-media-1" and row.status == "pushed"
            )
        else:
            with pytest.raises(DeliveryPending if page_mode == "incomplete" else DeliveryMismatch):
                reconcile_uncertain(session, row, cast(WechatClient, client), tmp_path, 60)
            assert row.status == "push_uncertain" and not row.payload["delivery"].get(
                "first_absence_at"
            )
