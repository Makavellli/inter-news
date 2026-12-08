"""FastAPI 本地管理控制台入口。"""

from __future__ import annotations

import asyncio
import json
import os
from collections.abc import AsyncIterator, Callable
from contextlib import asynccontextmanager
from datetime import datetime
from pathlib import Path
from typing import Annotated, Any, cast
from uuid import uuid4

from fastapi import BackgroundTasks, Depends, FastAPI, Header, HTTPException, Query, Request, status
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, StreamingResponse
from fastapi.staticfiles import StaticFiles

from club_news import __version__
from club_news.ai.review_api import test_model_connection
from club_news.config.loader import load_config
from club_news.config.models import OpenAICompatAIConfig
from club_news.storage.db import create_engine, create_session_factory, database_url_from_config
from club_news.storage.migrations import upgrade_to_head
from club_news.web.model_settings import (
    ModelSettings,
    ModelSettingsConflict,
    read_model_settings,
    save_model_settings,
    validate_connection,
)
from club_news.web.schemas import OperationCreate
from club_news.web.services import ConsoleService, serialize
from club_news.web.worker import OperationWorker

Role = str
ROLE_ORDER = {"viewer": 0, "operator": 1, "editor": 2, "config_admin": 3, "system_admin": 4}


def _resolve_config_dir(value: str | Path | None) -> Path:
    resolved = value if value is not None else os.getenv("CLUB_NEWS_CONFIG_DIR", "config")
    return Path(resolved)


def _build_service(config_dir: Path) -> ConsoleService:
    bundle = load_config(config_dir)
    database_url = database_url_from_config(bundle.app)
    upgrade_to_head(database_url)
    return ConsoleService(
        config_dir=config_dir,
        session_factory=create_session_factory(create_engine(database_url)),
        outputs_root=Path(bundle.app.paths.outputs),
        database_url=database_url,
    )


def _identity(
    x_club_news_actor: Annotated[str | None, Header()] = None,
    x_club_news_role: Annotated[str | None, Header()] = None,
) -> dict[str, str]:
    role = x_club_news_role or "system_admin"
    if role not in ROLE_ORDER:
        raise HTTPException(status_code=403, detail="unknown role")
    return {"actor": x_club_news_actor or "local-admin", "role": role}


def _require_role(identity: dict[str, str], required: str) -> None:
    if ROLE_ORDER[identity["role"]] < ROLE_ORDER[required]:
        raise HTTPException(status_code=403, detail=f"requires role: {required}")


def _service(request: Request) -> ConsoleService:
    return cast(ConsoleService, request.app.state.service)


def _require_local_write(request: Request, identity: dict[str, str], role: Role) -> None:
    _require_role(identity, role)
    loopback = {"localhost", "127.0.0.1", "::1"}
    origin = request.headers.get("origin")
    if (
        request.url.hostname not in loopback
        or not request.client
        or request.client.host not in loopback
        or (
            origin is not None
            and origin != str(request.base_url).rstrip("/")
            and origin not in {"http://127.0.0.1:5173", "http://localhost:5173"}
        )
    ):
        raise HTTPException(status_code=403, detail="仅允许本地控制台操作")


def create_app(
    *,
    config_dir: str | Path | None = None,
    start_worker: bool = True,
    frontend_dir: str | Path | None = None,
    request_restart: Callable[[], None] | None = None,
) -> FastAPI:
    resolved_config = _resolve_config_dir(config_dir)
    service = _build_service(resolved_config)
    worker = OperationWorker(service)
    instance_id = uuid4().hex
    restarting = False

    @asynccontextmanager
    async def lifespan(_app: FastAPI) -> AsyncIterator[None]:
        if start_worker:
            worker.start()
        yield
        if start_worker:
            worker.stop()

    app = FastAPI(
        title="Inter News Management Console",
        description="配置驱动、事实可追溯的足球新闻生产平台本地管理 API",
        version=__version__,
        lifespan=lifespan,
    )
    app.state.service = service
    app.state.worker = worker
    app.add_middleware(
        CORSMiddleware,
        allow_origins=["http://127.0.0.1:5173", "http://localhost:5173"],
        allow_credentials=False,
        allow_methods=["GET", "POST"],
        allow_headers=["Content-Type", "Idempotency-Key", "X-Club-News-Actor", "X-Club-News-Role"],
    )

    @app.get("/api/v1/health")
    def health() -> dict[str, Any]:
        return {
            "status": "ok",
            "version": __version__,
            "time": datetime.now().astimezone().isoformat(),
            "instance_id": instance_id,
            "restart_available": request_restart is not None,
        }

    @app.post("/api/v1/runtime/restart", status_code=status.HTTP_202_ACCEPTED)
    async def restart(
        request: Request,
        background_tasks: BackgroundTasks,
        identity: Annotated[dict[str, str], Depends(_identity)],
    ) -> dict[str, str]:
        nonlocal restarting
        _require_local_write(request, identity, "system_admin")
        if request_restart is None:
            raise HTTPException(status_code=503, detail="请通过 club-news web 启动后使用重启功能")
        if not restarting:
            if not worker.pause_if_idle():
                raise HTTPException(status_code=409, detail="请等待当前操作完成后再重启")
            restarting = True
            background_tasks.add_task(request_restart)
        return {"instance_id": instance_id}

    @app.get("/api/v1/meta")
    def meta(current: Annotated[ConsoleService, Depends(_service)]) -> dict[str, Any]:
        return current.meta()

    @app.get("/api/v1/dashboard")
    def dashboard(
        club_id: str,
        business_date: str,
        current: Annotated[ConsoleService, Depends(_service)],
    ) -> dict[str, Any]:
        return current.dashboard(club_id, business_date)

    @app.get("/api/v1/runs")
    def runs(
        current: Annotated[ConsoleService, Depends(_service)],
        club_id: str | None = None,
        page: Annotated[int, Query(ge=1)] = 1,
        page_size: Annotated[int, Query(ge=1, le=100)] = 25,
    ) -> dict[str, Any]:
        return current.list_runs(club_id, page, page_size)

    @app.get("/api/v1/runs/{run_id}")
    def run_detail(
        run_id: str, current: Annotated[ConsoleService, Depends(_service)]
    ) -> dict[str, Any]:
        result = current.run_detail(run_id)
        if result is None:
            raise HTTPException(status_code=404, detail="run not found")
        return result

    @app.get("/api/v1/stories")
    def stories(
        club_id: str,
        current: Annotated[ConsoleService, Depends(_service)],
        page: Annotated[int, Query(ge=1)] = 1,
        page_size: Annotated[int, Query(ge=1, le=100)] = 25,
        scope: Annotated[str, Query(pattern="^(all|publishable|translated|hold)$")] = (
            "publishable"
        ),
    ) -> dict[str, Any]:
        return current.list_stories(club_id, page, page_size, scope=scope)

    @app.get("/api/v1/stories/{story_id}")
    def story_detail(
        story_id: str, current: Annotated[ConsoleService, Depends(_service)]
    ) -> dict[str, Any]:
        result = current.story_detail(story_id)
        if result is None:
            raise HTTPException(status_code=404, detail="story not found")
        return result

    @app.get("/api/v1/editions")
    def editions(
        club_id: str,
        current: Annotated[ConsoleService, Depends(_service)],
        business_date: str | None = None,
        include_wechat_review: bool = False,
    ) -> list[dict[str, Any]]:
        return current.list_editions(
            club_id, business_date, include_wechat_review=include_wechat_review
        )

    @app.get("/api/v1/publications")
    def publications(
        club_id: str,
        current: Annotated[ConsoleService, Depends(_service)],
        business_date: str | None = None,
    ) -> list[dict[str, Any]]:
        return current.list_publications(club_id, business_date)

    @app.get("/api/v1/editions/{edition_id}")
    def edition_detail(
        edition_id: str, current: Annotated[ConsoleService, Depends(_service)]
    ) -> dict[str, Any]:
        result = current.edition_detail(edition_id)
        if result is None:
            raise HTTPException(status_code=404, detail="edition not found")
        return result

    @app.get("/api/v1/artifacts/{artifact_id}")
    def artifact(
        artifact_id: str, current: Annotated[ConsoleService, Depends(_service)]
    ) -> FileResponse:
        path = current.artifact_path(artifact_id)
        if path is None:
            raise HTTPException(status_code=404, detail="artifact not found")
        media_type = "text/html" if path.suffix.lower() == ".html" else "text/markdown"
        return FileResponse(path, media_type=media_type, filename=path.name)

    @app.get("/api/v1/config")
    def configuration(current: Annotated[ConsoleService, Depends(_service)]) -> dict[str, Any]:
        return current.configuration()

    @app.get("/api/v1/config/models")
    def model_settings(current: Annotated[ConsoleService, Depends(_service)]) -> dict[str, Any]:
        return read_model_settings(current.config_dir)

    @app.post("/api/v1/config/models")
    def update_model_settings(
        payload: ModelSettings,
        request: Request,
        current: Annotated[ConsoleService, Depends(_service)],
        identity: Annotated[dict[str, str], Depends(_identity)],
    ) -> dict[str, Any]:
        _require_local_write(request, identity, "config_admin")
        try:
            with current.session_factory() as session:
                return save_model_settings(current.config_dir, session, payload, identity["actor"])
        except ModelSettingsConflict as exc:
            raise HTTPException(status_code=409, detail=str(exc)) from exc
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc).splitlines()[0]) from exc

    @app.post("/api/v1/config/models/test")
    def check_model_connection(
        payload: OpenAICompatAIConfig,
        request: Request,
        current: Annotated[ConsoleService, Depends(_service)],
        identity: Annotated[dict[str, str], Depends(_identity)],
    ) -> dict[str, Any]:
        _require_local_write(request, identity, "config_admin")
        try:
            validate_connection(payload, current.bundle().ai)
            test_model_connection(payload)
        except (RuntimeError, ValueError) as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        return {"ok": True, "model": payload.model}

    @app.get("/api/v1/sources")
    def sources(
        current: Annotated[ConsoleService, Depends(_service)], club_id: str | None = None
    ) -> dict[str, Any]:
        return current.list_sources(club_id)

    @app.get("/api/v1/runtime")
    def runtime(
        club_id: str,
        business_date: str,
        current: Annotated[ConsoleService, Depends(_service)],
    ) -> dict[str, Any]:
        return current.runtime(club_id, business_date)

    @app.get("/api/v1/transfers")
    def transfers(
        club_id: str, current: Annotated[ConsoleService, Depends(_service)]
    ) -> dict[str, Any]:
        return current.list_transfers(club_id)

    @app.get("/api/v1/matches")
    def matches(
        club_id: str, current: Annotated[ConsoleService, Depends(_service)]
    ) -> dict[str, Any]:
        return current.list_matches(club_id)

    @app.get("/api/v1/quality")
    def quality(
        club_id: str, current: Annotated[ConsoleService, Depends(_service)]
    ) -> dict[str, Any]:
        return current.quality(club_id)

    @app.get("/api/v1/operations")
    def operations(
        current: Annotated[ConsoleService, Depends(_service)],
        page: Annotated[int, Query(ge=1)] = 1,
        page_size: Annotated[int, Query(ge=1, le=100)] = 25,
    ) -> dict[str, Any]:
        return current.list_operations(page, page_size)

    @app.get("/api/v1/operations/{operation_id}")
    def operation_detail(
        operation_id: str, current: Annotated[ConsoleService, Depends(_service)]
    ) -> dict[str, Any]:
        result = current.operation_detail(operation_id)
        if result is None:
            raise HTTPException(status_code=404, detail="operation not found")
        return result

    @app.post("/api/v1/operations", status_code=status.HTTP_202_ACCEPTED)
    def create_operation(
        payload: OperationCreate,
        current: Annotated[ConsoleService, Depends(_service)],
        identity: Annotated[dict[str, str], Depends(_identity)],
        idempotency_key: Annotated[str | None, Header()] = None,
    ) -> dict[str, Any]:
        capability = current.meta()["operations"]
        capability_row = next(
            (row for row in capability if row["id"] == payload.operation_id), None
        )
        if capability_row is None:
            raise HTTPException(status_code=400, detail="unknown operation")
        _require_role(identity, str(capability_row["permission"]))
        data = payload.model_dump()
        data["actor"] = identity["actor"]
        data["idempotency_key"] = idempotency_key or payload.idempotency_key
        try:
            row = current.create_operation(data)
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        worker.notify()
        return cast(dict[str, Any], serialize(row))

    @app.get("/api/v1/operations/{operation_id}/events")
    async def operation_events(
        operation_id: str,
        request: Request,
        current: Annotated[ConsoleService, Depends(_service)],
    ) -> StreamingResponse:
        async def stream() -> AsyncIterator[str]:
            seen = 0
            while not restarting and not await request.is_disconnected():
                detail = current.operation_detail(operation_id)
                if detail is None:
                    yield 'event: error\ndata: {"message":"not found"}\n\n'
                    return
                events = detail["events"]
                for event in events[seen:]:
                    event_data = json.dumps(event, ensure_ascii=False)
                    yield f"event: {event['event_type']}\ndata: {event_data}\n\n"
                seen = len(events)
                if detail["operation"]["status"] in {"success", "failed", "cancelled"}:
                    return
                await asyncio.sleep(0.5)

        return StreamingResponse(stream(), media_type="text/event-stream")

    resolved_frontend = Path(frontend_dir or "web/dist")
    if resolved_frontend.is_dir():
        assets = resolved_frontend / "assets"
        if assets.is_dir():
            app.mount("/assets", StaticFiles(directory=assets), name="assets")

        @app.get("/{path:path}", include_in_schema=False)
        def spa(path: str) -> FileResponse:
            requested = (resolved_frontend / path).resolve()
            try:
                requested.relative_to(resolved_frontend.resolve())
            except ValueError as exc:
                raise HTTPException(status_code=404) from exc
            if requested.is_file():
                return FileResponse(requested)
            return FileResponse(resolved_frontend / "index.html")

    return app
