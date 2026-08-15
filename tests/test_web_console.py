"""Local management console API and operation-queue tests."""

from __future__ import annotations

from pathlib import Path

from fastapi.testclient import TestClient
from sqlalchemy import func, select

from club_news import __version__
from club_news.storage.models import AuditEventRecord, OperationRequestRecord
from club_news.web.app import create_app
from club_news.web.capabilities import OPERATIONS, STAGES


def test_capability_catalog_covers_existing_cli_surface() -> None:
    assert len(OPERATIONS) == 44
    assert len(STAGES) == 13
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
        assert meta.json()["database_revision"] == "0019"
        assert len(meta.json()["operations"]) == 44
        assert len(meta.json()["stages"]) == 13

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
