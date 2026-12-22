"""Local management console API and operation-queue tests."""

from __future__ import annotations

import shutil
from pathlib import Path

import pytest
import yaml
from fastapi.testclient import TestClient
from sqlalchemy import func, select

from club_news import __version__
from club_news.storage.models import (
    AuditEventRecord,
    EditionRunRecord,
    JobRun,
    OperationRequestRecord,
    PublicationRecord,
    ReviewActionRecord,
    StageRun,
    StoryRecord,
)
from club_news.web.app import create_app
from club_news.web.capabilities import OPERATIONS, STAGES

REPO_ROOT = Path(__file__).resolve().parents[1]


def test_backup_assignment_is_saved_and_older_clients_do_not_clear_it(tmp_config_dir: Path) -> None:
    app = create_app(config_dir=tmp_config_dir, start_worker=False)
    endpoint = "/api/v1/config/models"
    primary = {
        "model": "primary",
        "base_url": "https://example.com/v1",
        "api_key_env": "QC_API_KEY",
    }
    backup = {**primary, "model": "backup", "api_key_env": "BACKUP_API_KEY"}
    with TestClient(app, base_url="http://127.0.0.1:8787", client=("127.0.0.1", 12345)) as client:
        current = client.get(endpoint).json()
        settings = {
            "version": current["version"],
            "connections": {"主审": primary, "备用": backup, "次选": {**backup, "model": "third"}},
            "review_connection": "主审",
            "review_fallback_connection": "备用",
            "review_additional_fallbacks": ["次选"],
            "wechat_review": "auto_edit",
        }
        response = client.post(endpoint, json=settings)
        assert response.status_code == 200, response.text
        assert response.json()["review_fallback_connection"] == "备用"
        settings.pop("review_fallback_connection")
        settings.pop("review_additional_fallbacks")
        settings["version"] = response.json()["version"]
        response = client.post(endpoint, json=settings)
        assert (
            response.status_code == 200 and response.json()["review_fallback_connection"] == "备用"
        )
        settings["version"] = response.json()["version"]
        assert response.json()["review_additional_fallbacks"] == ["次选"]
        settings["review_additional_fallbacks"] = ["备用"]
        assert client.post(endpoint, json=settings).status_code == 400
        settings.pop("review_additional_fallbacks")
        settings["review_fallback_connection"] = "主审"
        assert client.post(endpoint, json=settings).status_code == 400


def test_model_output_limits_and_default_override(tmp_config_dir: Path) -> None:
    base = tmp_config_dir / "ai.yaml"
    current = yaml.safe_load(base.read_text(encoding="utf-8"))
    current.update(
        provider="openai_compat",
        openai_compat={
            "model": "deepseek-chat",
            "base_url": "https://api.deepseek.com",
            "api_key_env": "DEEPSEEK_API_KEY",
            "max_tokens": 8192,
        },
    )
    base.write_text(yaml.safe_dump(current), encoding="utf-8")
    app = create_app(config_dir=tmp_config_dir, start_worker=False)
    endpoint = "/api/v1/config/models"
    gemini = {
        "model": "gemini-4-hydrogen",
        "base_url": "https://generativelanguage.googleapis.com/v1beta/openai/",
        "api_key_env": "GEMINI_API_KEY",
        "max_tokens": 65536,
    }
    with TestClient(app, base_url="http://127.0.0.1:8787", client=("127.0.0.1", 12345)) as client:
        initial = client.get(endpoint).json()
        assert initial["default_max_tokens"] == 8192
        assert initial["default_token_limits"]["output_tokens"] == 393216
        settings = {
            "version": initial["version"],
            "connections": {"Gemini": gemini},
            "review_connection": "Gemini",
            "wechat_review": "enforce",
            "default_max_tokens": 16384,
        }
        response = client.post(endpoint, json=settings)
        assert response.status_code == 200, response.text
        assert response.json()["default_max_tokens"] == 16384
        bundle = app.state.service.bundle()
        translation = bundle.ai.for_translation().openai_compat
        review = bundle.ai.for_wechat_review()
        assert translation is not None and translation.max_tokens == 16384
        assert review is not None and review.max_tokens == 65536

        settings.pop("default_max_tokens")
        settings["version"] = response.json()["version"]
        assert client.post(endpoint, json=settings).json()["default_max_tokens"] == 16384
        too_high = {**settings, "connections": {"Gemini": {**gemini, "max_tokens": 500000}}}
        assert client.post(endpoint, json=too_high).status_code == 422
        reset = client.post(endpoint, json={**settings, "default_max_tokens": None})
        assert reset.status_code == 200
        assert reset.json()["default_max_tokens"] == 8192


def test_web_restart_is_local_and_waits_for_idle_worker(
    tmp_config_dir: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    restarted: list[bool] = []
    app = create_app(
        config_dir=tmp_config_dir,
        start_worker=False,
        request_restart=lambda: restarted.append(True),
    )
    restart_path = "/api/v1/runtime/restart"
    with TestClient(app, base_url="http://127.0.0.1:8787", client=("127.0.0.1", 12345)) as client:
        health = client.get("/api/v1/health").json()
        assert health["restart_available"] is True
        assert (
            client.post(restart_path, headers={"Origin": "https://other.example"}).status_code
            == 403
        )
        assert (
            client.post(restart_path, headers={"X-Club-News-Role": "config_admin"}).status_code
            == 403
        )
        with monkeypatch.context() as patch:
            patch.setattr(app.state.worker, "pause_if_idle", lambda: False)
            assert client.post(restart_path).status_code == 409
        assert restarted == []
        accepted = client.post(restart_path)
        assert accepted.status_code == 202
        assert accepted.json()["instance_id"] == health["instance_id"]
        assert client.post(restart_path).status_code == 202
        assert restarted == [True]


def test_wechat_stage_api_distinguishes_skip_receipt_and_legacy(tmp_config_dir: Path) -> None:
    app = create_app(config_dir=tmp_config_dir, start_worker=False)
    with app.state.service.session_factory() as session:
        job = JobRun(club_id="inter", config_version="1", config_hash="test")
        session.add(job)
        session.flush()
        for index, (status, stats) in enumerate(
            [
                ("skipped", {"skipped": "auto_push_disabled", "skip_reason": "自动推送已关闭"}),
                ("success", {"draft_media_id": "draft-receipt"}),
                ("success", {"seconds": 0.0}),
                ("success", {"skipped": "dry_run"}),
            ]
        ):
            session.add(
                StageRun(
                    job_run_id=job.id, stage="wechat", ordering=index, status=status, stats=stats
                )
            )
        session.commit()
        job_id = job.id
    with TestClient(app) as client:
        rows = client.get(f"/api/v1/runs/{job_id}").json()["stages"]
    assert rows[0]["status"] == "skipped"
    assert rows[0]["stats"]["skip_reason"] == "自动推送已关闭"
    assert rows[1]["status"] == "success" and "display_status" not in rows[1]
    assert rows[2]["display_status"] == "unverified"
    assert rows[2]["status_note"]
    assert rows[3]["display_status"] == "skipped"


@pytest.mark.parametrize("matching_edition", [True, False])
def test_failed_run_shows_later_delivery_without_rewriting_history(
    tmp_config_dir: Path,
    matching_edition: bool,
) -> None:
    app = create_app(config_dir=tmp_config_dir, start_worker=False)
    with app.state.service.session_factory() as session:
        job = JobRun(
            club_id="inter",
            config_version="1",
            config_hash="test",
            status="failed",
            data={"edition_id": "bound-edition"},
        )
        session.add(job)
        session.flush()
        session.add(
            StageRun(
                job_run_id=job.id, stage="wechat", status="failed", error_message="旧的轮次中断"
            )
        )
        session.add(
            PublicationRecord(
                club_id="inter",
                business_date="2026-12-02",
                edition_id="bound-edition" if matching_edition else "other-edition",
                channel_id="wechat",
                status="pushed",
                external_id="later-receipt",
            )
        )
        session.commit()
        job_id = job.id
    with TestClient(app) as client:
        detail = client.get(f"/api/v1/runs/{job_id}").json()
    assert detail["run"]["status"] == "failed"
    stage = detail["stages"][0]
    assert stage["status"] == "failed" and stage["error_message"] == "旧的轮次中断"
    if matching_edition:
        assert stage["current_delivery"]["status"] == "pushed" and stage["status_note"]
    else:
        assert "current_delivery" not in stage


def test_console_publications_api(tmp_config_dir: Path) -> None:
    app = create_app(config_dir=tmp_config_dir, start_worker=False)
    with app.state.service.session_factory() as session:
        session.add(
            PublicationRecord(
                club_id="inter",
                business_date="2026-08-22",
                edition_id="edition-1",
                channel_id="wechat",
                status="draft",
                external_id="draft-1",
                attempt_count=1,
                payload={"title": "测试"},
            )
        )
        session.commit()

    with TestClient(app) as client:
        response = client.get("/api/v1/publications", params={"club_id": "inter"})
        assert response.status_code == 200
        rows = response.json()
        assert len(rows) == 1
        assert rows[0]["channel_id"] == "wechat"
        assert rows[0]["external_id"] == "draft-1"

        filtered = client.get(
            "/api/v1/publications", params={"club_id": "inter", "business_date": "2026-08-22"}
        )
        assert len(filtered.json()) == 1


def test_capability_catalog_covers_existing_cli_surface() -> None:
    assert len(OPERATIONS) == 50
    assert len(STAGES) == 14
    assert len({item.id for item in OPERATIONS}) == len(OPERATIONS)
    assert [stage.id for stage in STAGES] == [
        "collect",
        "normalize",
        "dedupe",
        "provenance",
        "stories",
        "facts",
        "score",
        "classify",
        "context",
        "rank",
        "edit",
        "report",
        "cards",
        "wechat",
    ]


def test_console_read_api_and_static_spa(tmp_config_dir: Path) -> None:
    frontend_dir = Path(__file__).resolve().parents[1] / "web" / "dist"
    app = create_app(config_dir=tmp_config_dir, start_worker=False, frontend_dir=frontend_dir)

    with TestClient(app) as client:
        health = client.get("/api/v1/health")
        assert health.status_code == 200
        assert health.json()["version"] == __version__

        meta = client.get("/api/v1/meta")
        assert meta.status_code == 200, meta.text
        assert meta.json()["database_revision"] == "0020"
        assert len(meta.json()["operations"]) == 50
        assert len(meta.json()["stages"]) == 14

        config = client.get("/api/v1/config")
        assert config.status_code == 200
        effective = config.json()["effective"]
        assert effective["sources"][0]["config"]["api_key"] == "***"
        assert effective["clustering"]["min_shared_tokens"] == 2

        dashboard = client.get(
            "/api/v1/dashboard", params={"club_id": "inter", "business_date": "2026-08-13"}
        )
        assert dashboard.status_code == 200
        assert dashboard.json()["counts"]["stories"] == 0

        for scope in ["all", "publishable", "translated", "hold"]:
            stories = client.get("/api/v1/stories", params={"club_id": "inter", "scope": scope})
            assert stories.status_code == 200, stories.text
            assert stories.json()["scope"] == scope
            assert stories.json()["items"] == []
        invalid = client.get("/api/v1/stories", params={"club_id": "inter", "scope": "bogus"})
        assert invalid.status_code == 422

        runtime = client.get(
            "/api/v1/runtime", params={"club_id": "inter", "business_date": "2026-08-13"}
        )
        assert runtime.status_code == 200
        assert runtime.json() == {"progress": None, "locks": [], "snapshots": []}

        page = client.get("/")
        assert page.status_code == 200
        assert "Inter News" in page.text


def test_operation_queue_executes_and_audits(tmp_config_dir: Path) -> None:
    app = create_app(config_dir=tmp_config_dir, start_worker=False, frontend_dir="missing")

    with TestClient(app) as client:
        response = client.post(
            "/api/v1/operations",
            headers={
                "Idempotency-Key": "normalize-20260813",
                "X-Club-News-Actor": "tester",
                "X-Club-News-Role": "operator",
            },
            json={
                "operation_id": "pipeline.normalize",
                "club_id": "inter",
                "business_date": "2026-08-13",
                "parameters": {},
                "reason": "API contract test",
            },
        )
        assert response.status_code == 202, response.text
        operation_id = response.json()["id"]

        duplicate = client.post(
            "/api/v1/operations",
            headers={
                "Idempotency-Key": "normalize-20260813",
                "X-Club-News-Role": "operator",
            },
            json={"operation_id": "pipeline.normalize", "parameters": {}},
        )
        assert duplicate.status_code == 202
        assert duplicate.json()["id"] == operation_id

        app.state.service.execute_operation(operation_id)
        detail = client.get(f"/api/v1/operations/{operation_id}")
        assert detail.status_code == 200
        assert detail.json()["operation"]["status"] == "success"
        assert [event["event_type"] for event in detail.json()["events"]] == [
            "queued",
            "running",
            "success",
        ]

        with app.state.service.session_factory() as session:
            assert session.scalar(select(func.count()).select_from(OperationRequestRecord)) == 1
            assert session.scalar(select(func.count()).select_from(AuditEventRecord)) == 2


def test_operation_api_enforces_permissions_and_required_parameters(
    tmp_config_dir: Path,
) -> None:
    app = create_app(config_dir=tmp_config_dir, start_worker=False, frontend_dir="missing")

    with TestClient(app) as client:
        forbidden = client.post(
            "/api/v1/operations",
            headers={"X-Club-News-Role": "viewer"},
            json={"operation_id": "pipeline.normalize"},
        )
        assert forbidden.status_code == 403, forbidden.text

        missing = client.post(
            "/api/v1/operations",
            headers={"X-Club-News-Role": "operator"},
            json={"operation_id": "edition.render", "parameters": {}},
        )
        assert missing.status_code == 400
        assert "edition_id" in missing.json()["detail"]


def test_wechat_push_failure_persists_publication_audit(
    tmp_config_dir: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """wechat.push 执行失败时, publication_records 的失败审计必须落库而不是随回滚丢失。"""
    monkeypatch.delenv("WECHAT_APP_ID", raising=False)
    monkeypatch.delenv("WECHAT_APP_SECRET", raising=False)
    template_dir = tmp_config_dir.parent / "wechat"
    template_dir.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(
        REPO_ROOT / "wechat" / "meazza_post_wechat_template_refine_v2.html",
        template_dir / "meazza_post_wechat_template_refine_v2.html",
    )
    app = create_app(config_dir=tmp_config_dir, start_worker=False, frontend_dir="missing")

    with app.state.service.session_factory() as session:
        session.add(
            EditionRunRecord(
                club_id="inter",
                business_date="2026-08-13",
                profile_id="daily-default",
                profile_version="1",
                input_snapshot_id="snapshot-1",
                status="draft",
                schema_version="1",
                config_hash="cfg",
            )
        )
        session.commit()
        edition_id = str(
            session.scalar(select(EditionRunRecord.id).where(EditionRunRecord.club_id == "inter"))
        )

    with TestClient(app) as client:
        response = client.post(
            "/api/v1/operations",
            headers={
                "Idempotency-Key": "wechat-push-failure-20260813",
                "X-Club-News-Actor": "tester",
                "X-Club-News-Role": "editor",
            },
            json={"operation_id": "wechat.push", "parameters": {"edition_id": edition_id}},
        )
        assert response.status_code == 202, response.text
        app.state.service.execute_operation(response.json()["id"])
        detail = client.get(f"/api/v1/operations/{response.json()['id']}")
        assert detail.json()["operation"]["status"] == "failed"
        assert "未配置微信公众号密钥" in detail.json()["operation"]["error_message"]

    with app.state.service.session_factory() as session:
        record = session.scalar(select(PublicationRecord))
    assert record is not None
    assert record.status == "failed"
    assert record.last_error is not None


def test_web_review_change_module_and_reset(tmp_config_dir: Path) -> None:
    """通过真实操作队列验证 Web 动作契约与恢复动作, 不直接调用领域方法。"""
    app = create_app(config_dir=tmp_config_dir, start_worker=False, frontend_dir="missing")
    with app.state.service.session_factory() as session:
        story = StoryRecord(club_id="inter", title="Test editorial story")
        session.add(story)
        session.commit()
        story_id = story.id
    with TestClient(app) as client:
        for action in ("change-module", "reset"):
            response = client.post(
                "/api/v1/operations",
                headers={
                    "Idempotency-Key": action,
                    "X-Club-News-Actor": "tester",
                    "X-Club-News-Role": "editor",
                },
                json={
                    "operation_id": "editorial.review",
                    "club_id": "inter",
                    "business_date": "2026-08-13",
                    "reason": "编辑纠偏",
                    "parameters": {"story": story_id, "action": action, "module": "player_life"},
                },
            )
            assert response.status_code == 202, response.text
            operation_id = response.json()["id"]
            app.state.service.execute_operation(operation_id)
            detail = client.get(f"/api/v1/operations/{operation_id}").json()
            assert detail["operation"]["status"] == "success", detail
    with app.state.service.session_factory() as session:
        reviews = list(
            session.scalars(select(ReviewActionRecord).order_by(ReviewActionRecord.created_at))
        )
        assert [row.action for row in reviews] == ["change_module", "reset"]
        assert reviews[0].module_id == "player_life"
        assert all(row.operator == "tester" for row in reviews)


def test_model_settings_separate_routes_and_guard_write(
    tmp_config_dir: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    app = create_app(config_dir=tmp_config_dir, start_worker=False)
    config_path = "/api/v1/config/models"
    sample = {
        "base_url": "https://example.com/v1",
        "model": "audit-model",
        "api_key_env": "AUDIT_API_KEY",
    }
    monkeypatch.setenv("AUDIT_API_KEY", "must-not-appear")
    tested: list[str] = []
    monkeypatch.setattr(
        "club_news.web.app.test_model_connection",
        lambda connection: tested.append(connection.model),
    )
    with TestClient(app, base_url="http://127.0.0.1:8787", client=("127.0.0.1", 12345)) as client:
        current = client.get(config_path).json()
        assert "auto_edit" in current["available_review_modes"]
        settings = {
            "version": current["version"],
            "connections": {"audit": sample},
            "translation_connection": None,
            "review_connection": "audit",
            "wechat_review": "auto_edit",
        }
        assert (
            client.post(
                config_path, json=settings, headers={"Origin": "https://foreign.example"}
            ).status_code
            == 403
        )
        assert (
            client.post(
                config_path, json=settings, headers={"X-Club-News-Role": "editor"}
            ).status_code
            == 403
        )
        assert client.post(f"{config_path}/test", json=sample).status_code == 200
        assert tested == ["audit-model"]
        saved = client.post(config_path, json=settings)
        assert saved.status_code == 200, saved.text
        assert saved.json()["credentials"] == {"audit": True}
        assert "must-not-appear" not in saved.text
        assert client.post(config_path, json=settings).status_code == 409
        settings["version"] = saved.json()["version"]
        other_host = {**sample, "base_url": "https://another.example/v1"}
        assert client.post(f"{config_path}/test", json=other_host).status_code == 400
    bundle = app.state.service.bundle()
    assert bundle.ai.wechat_review == "auto_edit"
    assert bundle.ai.for_translation().provider == "mock"
    assert bundle.ai.for_wechat_review().model == "audit-model"
    with app.state.service.session_factory() as session:
        audit = session.scalar(
            select(AuditEventRecord).where(AuditEventRecord.action == "config.ai.update")
        )
        assert audit and audit.after["review_connection"] == "audit"
