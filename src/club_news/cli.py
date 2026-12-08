"""Command-line interface for the inter-news project."""

from __future__ import annotations

import asyncio
import contextlib
import json
import os
import subprocess
import sys
import webbrowser
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Annotated
from zoneinfo import ZoneInfo

import typer
from dotenv import load_dotenv
from sqlalchemy import func, select

from club_news import __version__
from club_news.ai.factory import build_polish_provider
from club_news.ai.polish import resolve_polish_system_prompt
from club_news.ai.providers import MockProvider
from club_news.calibration import (
    build_calibration_proposer,
    collect_calibration_signals,
    resolve_calibration_system_prompt,
)
from club_news.config.loader import ConfigLoadError, load_config
from club_news.config.models import ConfigBundle, QualityTargets
from club_news.config.overrides import parse_override_spec
from club_news.config.redaction import redact_yaml
from club_news.jobs import run_pipeline
from club_news.jobs.runner import STAGES
from club_news.logging_setup import configure_logging
from club_news.pipeline.classify import classify_stories
from club_news.pipeline.clusterer import cluster_stories, update_story_lifecycle
from club_news.pipeline.collector import CollectSummary, collect_club, config_hash
from club_news.pipeline.compose import compose_edition, render_edition_artifact
from club_news.pipeline.context import apply_context_override, build_editorial_contexts
from club_news.pipeline.coverage import prepare_snapshot
from club_news.pipeline.deduper import dedupe_club
from club_news.pipeline.discovery import (
    add_candidate,
    approve_candidate,
    list_candidates,
    scan_source_candidates,
)
from club_news.pipeline.editor import EditSummary, edit_stories
from club_news.pipeline.evaluate import (
    EvaluationInputs,
    compute_metrics,
    latest_evaluation,
    save_evaluation,
)
from club_news.pipeline.experiment import (
    decide_experiment,
    list_experiments,
    run_experiment,
    write_comparison_report,
)
from club_news.pipeline.facts import build_facts
from club_news.pipeline.health import latest_health, snapshot_source_health
from club_news.pipeline.match import (
    add_callup,
    add_lineup_rows,
    add_squad_membership,
    upsert_fixture,
)
from club_news.pipeline.normalizer import normalize_club
from club_news.pipeline.provenance import analyze_provenance
from club_news.pipeline.rank import rank_stories
from club_news.pipeline.reliability import compute_reliability_snapshots, latest_reliability
from club_news.pipeline.report import build_daily_report
from club_news.pipeline.review import add_review_action, list_review_actions
from club_news.pipeline.scorer import score_stories
from club_news.pipeline.transfer import (
    compute_probability,
    extract_transfer_claims,
    list_cases,
    record_outcome,
)
from club_news.sources import build_default_registry
from club_news.sources.base import SourceError
from club_news.sources.http import HttpClient
from club_news.storage.db import (
    create_engine,
    create_session_factory,
    database_url_from_config,
)
from club_news.storage.migrations import current_revision, upgrade_to_head
from club_news.storage.models import (
    FixtureRecord,
    InputSnapshotRecord,
    JobLockRecord,
    JobStatus,
    NationalTeamCallupRecord,
    StageStatus,
    StoryDecisionRecord,
    TransferClaimRecord,
    TransferProbabilitySnapshotRecord,
)
from club_news.storage.repository import JobRunRepository, StageRunRepository
from club_news.wechat.client import WechatApiError, WechatClient
from club_news.wechat.publisher import (
    delete_edition_draft,
    publish_edition_draft,
    push_edition_draft,
)

app = typer.Typer(
    name="club-news",
    help="俱乐部新闻生产系统 (Phase 2: 采集框架)。",
    invoke_without_command=True,
    no_args_is_help=False,
)

config_app = typer.Typer(help="配置校验与查看。")
db_app = typer.Typer(help="SQLite 数据库迁移与状态。")
source_app = typer.Typer(help="信源管理与测试。")
app.add_typer(config_app, name="config")
app.add_typer(db_app, name="db")
app.add_typer(source_app, name="source")
discovery_app = typer.Typer(help="信源候选发现与审批(绝不直接启用生产采集)。")
app.add_typer(discovery_app, name="discovery")
match_app = typer.Typer(help="比赛/阵容/国脚结构化数据(Phase 16)。")
app.add_typer(match_app, name="match")
experiment_app = typer.Typer(help="A/B 权重实验与写回(自我进化)。")
app.add_typer(experiment_app, name="experiment")


calibrate_app = typer.Typer(help="编辑策略校准: 采集纠偏信号 + LLM 调整提案(不自动应用)。")
app.add_typer(calibrate_app, name="calibrate")


def _calibrate_outputs_root(bundle: ConfigBundle, outputs_dir: str | None) -> Path:
    return Path(outputs_dir or bundle.app.paths.outputs)


def _calibrate_date_value(bundle: ConfigBundle, report_date: str | None) -> str:
    return report_date or datetime.now(ZoneInfo(bundle.app.job.timezone)).date().isoformat()


@calibrate_app.command("collect")
def calibrate_collect_cmd(
    club: Annotated[
        str | None, typer.Option("--club", help="俱乐部 ID, 默认取配置 default_club。")
    ] = None,
    report_date: Annotated[
        str | None, typer.Option("--date", help="业务日期 YYYY-MM-DD, 缺省今天。")
    ] = None,
    lookback_days: Annotated[
        int, typer.Option("--lookback-days", min=1, max=90, help="待观察言论回看天数。")
    ] = 14,
    outputs_dir: Annotated[str | None, typer.Option("--outputs-dir", help="输出目录。")] = None,
    config_dir: Annotated[str | None, typer.Option("--config-dir", help="配置文件目录。")] = None,
) -> None:
    """采集人工纠偏信号与待观察的名宿/媒体言论(确定性, 不调用 LLM)。"""
    try:
        bundle = load_config(_resolve_config_dir(config_dir))
        club_id = _require_club(club, bundle)
        date_value = _calibrate_date_value(bundle, report_date)
        database_url = database_url_from_config(bundle.app)
        upgrade_to_head(database_url)
        session_factory = create_session_factory(create_engine(database_url))
        with session_factory() as session:
            signals = collect_calibration_signals(
                session,
                club_id=club_id,
                business_date=report_date,
                lookback_days=lookback_days,
            )
        out_dir = (
            _calibrate_outputs_root(bundle, outputs_dir) / date_value / club_id / "calibration"
        )
        out_dir.mkdir(parents=True, exist_ok=True)
        path = out_dir / "signals.json"
        path.write_text(json.dumps(signals, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    except ConfigLoadError as exc:
        typer.secho(f"配置无效: {exc}", fg=typer.colors.RED, err=True)
        raise typer.Exit(code=2) from exc
    typer.secho(f"[OK] 校准信号已写入: {path}", fg=typer.colors.GREEN)
    typer.echo(
        f"  人工纠偏 {len(signals['review_disagreements'])} 条; "
        f"待观察言论 {len(signals['held_commentary'])} 条"
    )


@calibrate_app.command("propose")
def calibrate_propose_cmd(
    club: Annotated[
        str | None, typer.Option("--club", help="俱乐部 ID, 默认取配置 default_club。")
    ] = None,
    report_date: Annotated[
        str | None, typer.Option("--date", help="业务日期 YYYY-MM-DD, 缺省今天。")
    ] = None,
    signals: Annotated[
        str | None, typer.Option("--signals", help="信号 JSON 路径; 缺省现场采集。")
    ] = None,
    outputs_dir: Annotated[str | None, typer.Option("--outputs-dir", help="输出目录。")] = None,
    config_dir: Annotated[str | None, typer.Option("--config-dir", help="配置文件目录。")] = None,
) -> None:
    """用 LLM 生成调整提案(确定性校验, 不自动改配置; review 后手工改 YAML 或转 experiment)。"""
    try:
        bundle = load_config(_resolve_config_dir(config_dir))
        club_id = _require_club(club, bundle)
        date_value = _calibrate_date_value(bundle, report_date)
        database_url = database_url_from_config(bundle.app)
        upgrade_to_head(database_url)
        session_factory = create_session_factory(create_engine(database_url))
        with session_factory() as session:
            if signals:
                payload = json.loads(Path(signals).read_text(encoding="utf-8"))
            else:
                payload = collect_calibration_signals(
                    session,
                    club_id=club_id,
                    business_date=report_date,
                    lookback_days=14,
                )
        system_prompt = resolve_calibration_system_prompt(bundle.prompts)
        proposer = build_calibration_proposer(bundle.ai, system_prompt=system_prompt)
        result = proposer.propose(payload, bundle)
        out_dir = (
            _calibrate_outputs_root(bundle, outputs_dir) / date_value / club_id / "calibration"
        )
        out_dir.mkdir(parents=True, exist_ok=True)
        path = out_dir / "proposal.json"
        path.write_text(json.dumps(result, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    except ConfigLoadError as exc:
        typer.secho(f"配置无效: {exc}", fg=typer.colors.RED, err=True)
        raise typer.Exit(code=2) from exc
    except Exception as exc:
        typer.secho(f"calibrate propose 失败: {exc}", fg=typer.colors.RED, err=True)
        raise typer.Exit(code=2) from exc
    typer.secho(f"[OK] 提案已写入(未应用): {path}", fg=typer.colors.GREEN)
    for warning in result.get("warnings") or []:
        typer.echo(f"  [校验] {warning}")
    proposal = result.get("proposal") or {}
    if proposal.get("classification") or proposal.get("ranking_weights"):
        typer.echo(
            "  提示: review 后手工改 YAML, 或用 experiment run --override 做 A/B 再裁决写回。"
        )


@app.command("web")
def web_cmd(
    host: Annotated[str, typer.Option("--host", help="监听地址, 默认仅本机访问。")] = "127.0.0.1",
    port: Annotated[int, typer.Option("--port", min=1, max=65535)] = 8765,
    open_browser: Annotated[
        bool, typer.Option("--open/--no-open", help="启动后打开浏览器。")
    ] = True,
    config_dir: Annotated[str | None, typer.Option("--config-dir", help="配置文件目录。")] = None,
    serve: Annotated[bool, typer.Option("--serve", hidden=True)] = False,
) -> None:
    """启动本地 UI 管理控制台。"""
    if host not in {"127.0.0.1", "localhost", "::1"}:
        typer.secho(
            "当前控制台只支持回环地址, 远程访问需先配置真实认证。",
            fg=typer.colors.RED,
            err=True,
        )
        raise typer.Exit(code=2)
    try:
        import uvicorn
    except ImportError as exc:
        typer.secho("缺少 Web 运行依赖, 请先执行 uv sync --dev", fg=typer.colors.RED, err=True)
        raise typer.Exit(code=2) from exc
    restart_exit_code = 75
    if not serve:
        address = f"[{host}]" if host == "::1" else host
        url = f"http://{address}:{port}"
        if open_browser:
            webbrowser.open(url)
        typer.secho(f"管理控制台: {url}", fg=typer.colors.GREEN)
        command = [
            sys.executable,
            "-m",
            "club_news",
            "web",
            "--serve",
            "--no-open",
            "--host",
            host,
            "--port",
            str(port),
        ]
        if config_dir is not None:
            command.extend(["--config-dir", config_dir])
        try:
            while (
                exit_code := subprocess.run(command, check=False).returncode
            ) == restart_exit_code:
                typer.echo("正在重启 Web 服务…")
        except KeyboardInterrupt:
            return
        if exit_code:
            raise typer.Exit(code=exit_code)
        return

    from club_news.web.app import create_app

    dotenv_path = Path.cwd() / ".env"
    load_dotenv(dotenv_path if dotenv_path.is_file() else None)
    restarting = False

    def request_restart() -> None:
        nonlocal restarting
        restarting = True
        server.should_exit = True

    server = uvicorn.Server(
        uvicorn.Config(
            create_app(config_dir=_resolve_config_dir(config_dir), request_restart=request_restart),
            host=host,
            port=port,
            proxy_headers=False,
            timeout_graceful_shutdown=5,
        )
    )
    server.run()
    if restarting:
        raise typer.Exit(code=restart_exit_code)
    if not server.started:
        raise typer.Exit(code=1)


def _version_callback(value: bool) -> None:
    if value:
        typer.echo(__version__)
        raise typer.Exit


@app.callback()
def main(
    ctx: typer.Context,
    version: Annotated[
        bool | None,
        typer.Option("--version", callback=_version_callback, is_eager=True, help="显示版本。"),
    ] = None,
) -> None:
    """Configure structured logging and show help when no subcommand is given."""
    # Web 服务子进程每次启动单独读取 .env。
    if ctx.invoked_subcommand != "web":
        load_dotenv()
    configure_logging()
    if ctx.invoked_subcommand is None:
        typer.echo(ctx.get_help())


def _resolve_config_dir(value: str | None) -> Path:
    return Path(value) if value else Path(os.getenv("CLUB_NEWS_CONFIG_DIR", "config"))


def _require_club(club: str | None, bundle: ConfigBundle) -> str:
    club_id = club or bundle.app.default_club
    if club_id is None:
        typer.secho("未指定 --club 且配置缺少 default_club", fg=typer.colors.RED, err=True)
        raise typer.Exit(code=2)
    return club_id


@config_app.command("validate")
def config_validate(
    config_dir: Annotated[str | None, typer.Option("--config-dir", help="配置文件目录。")] = None,
) -> None:
    """Validate all YAML configuration files and cross-file references."""
    try:
        bundle = load_config(_resolve_config_dir(config_dir))
    except ConfigLoadError as exc:
        typer.secho(f"配置无效: {exc}", fg=typer.colors.RED, err=True)
        raise typer.Exit(code=2) from exc
    enabled = sum(1 for source in bundle.sources if source.enabled)
    typer.secho(f"[OK] 配置有效 (schema_version={bundle.schema_version})", fg=typer.colors.GREEN)
    typer.echo(
        f"  俱乐部: {len(bundle.clubs)}; 信源: {len(bundle.sources)} "
        f"(启用 {enabled}); 记者: {len(bundle.reporters)}"
    )


@config_app.command("show")
def config_show(
    config_dir: Annotated[str | None, typer.Option("--config-dir", help="配置文件目录。")] = None,
) -> None:
    """Print the merged configuration with secret values redacted."""
    try:
        bundle = load_config(_resolve_config_dir(config_dir))
    except ConfigLoadError as exc:
        typer.secho(f"配置无效: {exc}", fg=typer.colors.RED, err=True)
        raise typer.Exit(code=2) from exc
    typer.echo(redact_yaml(bundle.model_dump(mode="json")))


@db_app.command("upgrade")
def db_upgrade(
    config_dir: Annotated[str | None, typer.Option("--config-dir", help="配置文件目录。")] = None,
) -> None:
    """Create or migrate the SQLite database to the latest schema."""
    try:
        bundle = load_config(_resolve_config_dir(config_dir))
        database_url = database_url_from_config(bundle.app)
        upgrade_to_head(database_url)
    except ConfigLoadError as exc:
        typer.secho(f"配置无效: {exc}", fg=typer.colors.RED, err=True)
        raise typer.Exit(code=2) from exc
    except Exception as exc:
        typer.secho(f"数据库迁移失败: {exc}", fg=typer.colors.RED, err=True)
        raise typer.Exit(code=2) from exc
    typer.secho("[OK] 数据库已升级到最新版本", fg=typer.colors.GREEN)
    typer.echo(f"  数据库: {database_url}")


@db_app.command("status")
def db_status(
    config_dir: Annotated[str | None, typer.Option("--config-dir", help="配置文件目录。")] = None,
) -> None:
    """Show the SQLite database path and current migration revision."""
    try:
        bundle = load_config(_resolve_config_dir(config_dir))
        database_url = database_url_from_config(bundle.app)
        revision = current_revision(database_url)
    except ConfigLoadError as exc:
        typer.secho(f"配置无效: {exc}", fg=typer.colors.RED, err=True)
        raise typer.Exit(code=2) from exc
    typer.echo(f"数据库: {database_url}")
    typer.echo(f"当前迁移版本: {revision or '(未迁移)'}")


@source_app.command("list")
def source_list(
    config_dir: Annotated[str | None, typer.Option("--config-dir", help="配置文件目录。")] = None,
) -> None:
    """List configured sources and their enabled state."""
    try:
        bundle = load_config(_resolve_config_dir(config_dir))
    except ConfigLoadError as exc:
        typer.secho(f"配置无效: {exc}", fg=typer.colors.RED, err=True)
        raise typer.Exit(code=2) from exc
    for source in bundle.sources:
        marker = "on " if source.enabled else "off"
        roles = ",".join(source.roles) or "-"
        typer.echo(
            f"{marker} {source.id:<22} {source.type:<10} "
            f"p{source.priority:>3} {source.verification_status:<8} {roles}"
        )


@source_app.command("test")
def source_test(
    source_id: Annotated[str, typer.Argument(help="要测试的信源 ID。")],
    since_hours: Annotated[
        int,
        typer.Option("--since-hours", min=1, max=168, help="采集窗口小时数。"),
    ] = 30,
    config_dir: Annotated[str | None, typer.Option("--config-dir", help="配置文件目录。")] = None,
) -> None:
    """Fetch one source once without persisting anything."""
    try:
        bundle = load_config(_resolve_config_dir(config_dir))
        source = next((item for item in bundle.sources if item.id == source_id), None)
        if source is None:
            typer.secho(f"信源不存在: {source_id}", fg=typer.colors.RED, err=True)
            raise typer.Exit(code=2)
        registry = build_default_registry()
        adapter = registry.resolve(source)
        since = datetime.now(UTC) - timedelta(hours=since_hours)
        result = asyncio.run(adapter.collect(source, since, HttpClient()))
    except ConfigLoadError as exc:
        typer.secho(f"配置无效: {exc}", fg=typer.colors.RED, err=True)
        raise typer.Exit(code=2) from exc
    except SourceError as exc:
        typer.secho(f"测试失败 ({exc.kind}): {exc}", fg=typer.colors.RED, err=True)
        raise typer.Exit(code=2) from exc
    typer.secho(f"[OK] {source_id}: 采集 {len(result.items)} 条", fg=typer.colors.GREEN)
    for item in result.items[:5]:
        published = item.published_at.strftime("%Y-%m-%d %H:%M") if item.published_at else "?"
        typer.echo(f"  - {published}Z | {item.title[:70]}")


@app.command("collect")
def collect_cmd(
    club: Annotated[
        str | None, typer.Option("--club", help="俱乐部 ID, 默认取配置 default_club。")
    ] = None,
    since_hours: Annotated[
        int | None,
        typer.Option("--since-hours", min=1, max=168, help="采集窗口小时数。"),
    ] = None,
    config_dir: Annotated[str | None, typer.Option("--config-dir", help="配置文件目录。")] = None,
) -> None:
    """Collect all enabled sources for a club and persist NewsItems."""
    try:
        bundle = load_config(_resolve_config_dir(config_dir))
        club_id = club or bundle.app.default_club
        if club_id is None:
            typer.secho("未指定 --club 且配置缺少 default_club", fg=typer.colors.RED, err=True)
            raise typer.Exit(code=2)
        hours = since_hours if since_hours is not None else bundle.app.job.lookback_hours
        since = datetime.now(UTC) - timedelta(hours=hours)
        database_url = database_url_from_config(bundle.app)
        upgrade_to_head(database_url)
        engine = create_engine(database_url)
        session_factory = create_session_factory(engine)
        summary = asyncio.run(
            collect_club(
                bundle=bundle,
                club_id=club_id,
                since=since,
                session_factory=session_factory,
                registry=build_default_registry(),
                http=HttpClient(),
            )
        )
    except ConfigLoadError as exc:
        typer.secho(f"配置无效: {exc}", fg=typer.colors.RED, err=True)
        raise typer.Exit(code=2) from exc
    except Exception as exc:
        typer.secho(f"采集失败: {exc}", fg=typer.colors.RED, err=True)
        raise typer.Exit(code=2) from exc
    _print_collect_summary(summary)
    if summary.status == JobStatus.FAILED:
        raise typer.Exit(code=2)


@app.command("normalize")
def normalize_cmd(
    club: Annotated[
        str | None, typer.Option("--club", help="俱乐部 ID, 默认取配置 default_club。")
    ] = None,
    config_dir: Annotated[str | None, typer.Option("--config-dir", help="配置文件目录。")] = None,
) -> None:
    """Recompute normalization fields and content hashes for a club."""
    updated = 0
    job_id = ""
    try:
        bundle = load_config(_resolve_config_dir(config_dir))
        club_id = _require_club(club, bundle)
        database_url = database_url_from_config(bundle.app)
        upgrade_to_head(database_url)
        session_factory = create_session_factory(create_engine(database_url))
        with session_factory() as session:
            jobs = JobRunRepository(session)
            job = jobs.create(
                club_id=club_id,
                config_version=str(bundle.schema_version),
                config_hash=config_hash(bundle),
                trigger="normalize",
            )
            jobs.start(job)
            stages = StageRunRepository(session)
            stage = stages.create(job_run_id=job.id, stage="normalize", ordering=1)
            stages.start(stage)
            updated = normalize_club(session, club_id=club_id, rules=bundle.normalization)
            stages.finish(stage, status=StageStatus.SUCCESS, stats={"updated": updated})
            jobs.finish(job, status=JobStatus.SUCCESS)
            job_id = job.id
            session.commit()
    except ConfigLoadError as exc:
        typer.secho(f"配置无效: {exc}", fg=typer.colors.RED, err=True)
        raise typer.Exit(code=2) from exc
    except Exception as exc:
        typer.secho(f"规范化失败: {exc}", fg=typer.colors.RED, err=True)
        raise typer.Exit(code=2) from exc
    typer.secho(f"[OK] 规范化完成: 更新 {updated} 条", fg=typer.colors.GREEN)
    typer.echo(f"  Job: {job_id}")


@app.command("dedupe")
def dedupe_cmd(
    club: Annotated[
        str | None, typer.Option("--club", help="俱乐部 ID, 默认取配置 default_club。")
    ] = None,
    config_dir: Annotated[str | None, typer.Option("--config-dir", help="配置文件目录。")] = None,
) -> None:
    """Detect exact-duplicate candidates; nothing is merged or removed."""
    created = 0
    job_id = ""
    try:
        bundle = load_config(_resolve_config_dir(config_dir))
        club_id = _require_club(club, bundle)
        database_url = database_url_from_config(bundle.app)
        upgrade_to_head(database_url)
        session_factory = create_session_factory(create_engine(database_url))
        with session_factory() as session:
            jobs = JobRunRepository(session)
            job = jobs.create(
                club_id=club_id,
                config_version=str(bundle.schema_version),
                config_hash=config_hash(bundle),
                trigger="dedupe",
            )
            jobs.start(job)
            stages = StageRunRepository(session)
            stage = stages.create(job_run_id=job.id, stage="dedupe", ordering=1)
            stages.start(stage)
            created = dedupe_club(
                session, club_id=club_id, rules_version=bundle.normalization.rules_version
            )
            stages.finish(stage, status=StageStatus.SUCCESS, stats={"created": created})
            jobs.finish(job, status=JobStatus.SUCCESS)
            job_id = job.id
            session.commit()
    except ConfigLoadError as exc:
        typer.secho(f"配置无效: {exc}", fg=typer.colors.RED, err=True)
        raise typer.Exit(code=2) from exc
    except Exception as exc:
        typer.secho(f"去重失败: {exc}", fg=typer.colors.RED, err=True)
        raise typer.Exit(code=2) from exc
    typer.secho(f"[OK] 去重候选完成: 新增 {created} 对", fg=typer.colors.GREEN)
    typer.echo(f"  Job: {job_id}")


@app.command("provenance")
def provenance_cmd(
    club: Annotated[
        str | None, typer.Option("--club", help="俱乐部 ID, 默认取配置 default_club。")
    ] = None,
    config_dir: Annotated[str | None, typer.Option("--config-dir", help="配置文件目录。")] = None,
) -> None:
    """Derive publisher and origin/reporter edges for a club."""
    created = 0
    unknown = 0
    job_id = ""
    try:
        bundle = load_config(_resolve_config_dir(config_dir))
        club_id = _require_club(club, bundle)
        database_url = database_url_from_config(bundle.app)
        upgrade_to_head(database_url)
        session_factory = create_session_factory(create_engine(database_url))
        with session_factory() as session:
            jobs = JobRunRepository(session)
            job = jobs.create(
                club_id=club_id,
                config_version=str(bundle.schema_version),
                config_hash=config_hash(bundle),
                trigger="provenance",
            )
            jobs.start(job)
            stages = StageRunRepository(session)
            stage = stages.create(job_run_id=job.id, stage="provenance", ordering=1)
            stages.start(stage)
            created, unknown = analyze_provenance(
                session, club_id=club_id, reporters=bundle.reporters
            )
            stages.finish(stage, status=StageStatus.SUCCESS, stats={"created": created})
            jobs.finish(job, status=JobStatus.SUCCESS)
            job_id = job.id
            session.commit()
    except ConfigLoadError as exc:
        typer.secho(f"配置无效: {exc}", fg=typer.colors.RED, err=True)
        raise typer.Exit(code=2) from exc
    except Exception as exc:
        typer.secho(f"来源追踪失败: {exc}", fg=typer.colors.RED, err=True)
        raise typer.Exit(code=2) from exc
    typer.secho(
        f"[OK] 来源追踪完成: 生成 {created} 条关系 (未知来源 {unknown})", fg=typer.colors.GREEN
    )
    typer.echo(f"  Job: {job_id}")


@app.command("stories")
def stories_cmd(
    club: Annotated[
        str | None, typer.Option("--club", help="俱乐部 ID, 默认取配置 default_club。")
    ] = None,
    config_dir: Annotated[str | None, typer.Option("--config-dir", help="配置文件目录。")] = None,
) -> None:
    """Cluster news items into stories and refresh lifecycle."""
    created = 0
    job_id = ""
    try:
        bundle = load_config(_resolve_config_dir(config_dir))
        club_id = _require_club(club, bundle)
        database_url = database_url_from_config(bundle.app)
        upgrade_to_head(database_url)
        session_factory = create_session_factory(create_engine(database_url))
        with session_factory() as session:
            jobs = JobRunRepository(session)
            job = jobs.create(
                club_id=club_id,
                config_version=str(bundle.schema_version),
                config_hash=config_hash(bundle),
                trigger="stories",
            )
            jobs.start(job)
            stages = StageRunRepository(session)
            stage = stages.create(job_run_id=job.id, stage="stories", ordering=1)
            stages.start(stage)
            created, total = cluster_stories(session, club_id=club_id, rules=bundle.clustering)
            updated = update_story_lifecycle(session, club_id=club_id, rules=bundle.clustering)
            stages.finish(
                stage,
                status=StageStatus.SUCCESS,
                stats={"created": created, "total": total, "lifecycle": updated},
            )
            jobs.finish(job, status=JobStatus.SUCCESS)
            job_id = job.id
            session.commit()
    except ConfigLoadError as exc:
        typer.secho(f"配置无效: {exc}", fg=typer.colors.RED, err=True)
        raise typer.Exit(code=2) from exc
    except Exception as exc:
        typer.secho(f"Story 聚类失败: {exc}", fg=typer.colors.RED, err=True)
        raise typer.Exit(code=2) from exc
    typer.secho(f"[OK] Story 聚类完成: 新建 {created} 个", fg=typer.colors.GREEN)
    typer.echo(f"  Job: {job_id}")


@app.command("facts")
def facts_cmd(
    club: Annotated[
        str | None, typer.Option("--club", help="俱乐部 ID, 默认取配置 default_club。")
    ] = None,
    config_dir: Annotated[str | None, typer.Option("--config-dir", help="配置文件目录。")] = None,
) -> None:
    """Extract facts with evidence and group contradictions."""
    created = 0
    conflicts = 0
    job_id = ""
    try:
        bundle = load_config(_resolve_config_dir(config_dir))
        club_id = _require_club(club, bundle)
        database_url = database_url_from_config(bundle.app)
        upgrade_to_head(database_url)
        session_factory = create_session_factory(create_engine(database_url))
        with session_factory() as session:
            jobs = JobRunRepository(session)
            job = jobs.create(
                club_id=club_id,
                config_version=str(bundle.schema_version),
                config_hash=config_hash(bundle),
                trigger="facts",
            )
            jobs.start(job)
            stages = StageRunRepository(session)
            stage = stages.create(job_run_id=job.id, stage="facts", ordering=1)
            stages.start(stage)
            created, conflicts = build_facts(session, club_id=club_id, provider=MockProvider())
            stages.finish(stage, status=StageStatus.SUCCESS, stats={"created": created})
            jobs.finish(job, status=JobStatus.SUCCESS)
            job_id = job.id
            session.commit()
    except ConfigLoadError as exc:
        typer.secho(f"配置无效: {exc}", fg=typer.colors.RED, err=True)
        raise typer.Exit(code=2) from exc
    except Exception as exc:
        typer.secho(f"事实抽取失败: {exc}", fg=typer.colors.RED, err=True)
        raise typer.Exit(code=2) from exc
    typer.secho(f"[OK] 事实抽取完成: 新建 {created} 条 (冲突组 {conflicts})", fg=typer.colors.GREEN)
    typer.echo(f"  Job: {job_id}")


@app.command("score")
def score_cmd(
    club: Annotated[
        str | None, typer.Option("--club", help="俱乐部 ID, 默认取配置 default_club。")
    ] = None,
    config_dir: Annotated[str | None, typer.Option("--config-dir", help="配置文件目录。")] = None,
) -> None:
    """Score stories and record editorial decisions."""
    scored = 0
    job_id = ""
    try:
        bundle = load_config(_resolve_config_dir(config_dir))
        club_id = _require_club(club, bundle)
        database_url = database_url_from_config(bundle.app)
        upgrade_to_head(database_url)
        session_factory = create_session_factory(create_engine(database_url))
        with session_factory() as session:
            jobs = JobRunRepository(session)
            job = jobs.create(
                club_id=club_id,
                config_version=str(bundle.schema_version),
                config_hash=config_hash(bundle),
                trigger="score",
            )
            jobs.start(job)
            stages = StageRunRepository(session)
            stage = stages.create(job_run_id=job.id, stage="score", ordering=1)
            stages.start(stage)
            scored = score_stories(
                session,
                club_id=club_id,
                rules=bundle.scoring,
                authority_source_ids=_authority_sources(bundle),
            )
            stages.finish(stage, status=StageStatus.SUCCESS, stats={"scored": scored})
            jobs.finish(job, status=JobStatus.SUCCESS)
            job_id = job.id
            session.commit()
        with session_factory() as session:
            rows = session.execute(
                select(StoryDecisionRecord.publish_level, func.count())
                .where(StoryDecisionRecord.club_id == club_id)
                .group_by(StoryDecisionRecord.publish_level)
            ).all()
    except ConfigLoadError as exc:
        typer.secho(f"配置无效: {exc}", fg=typer.colors.RED, err=True)
        raise typer.Exit(code=2) from exc
    except Exception as exc:
        typer.secho(f"评分失败: {exc}", fg=typer.colors.RED, err=True)
        raise typer.Exit(code=2) from exc
    level_summary = ", ".join(f"{level}={count}" for level, count in rows)
    typer.secho(f"[OK] 评分完成: 处理 {scored} 个 Story ({level_summary})", fg=typer.colors.GREEN)
    typer.echo(f"  Job: {job_id}")


@app.command("report")
def report_cmd(
    club: Annotated[
        str | None, typer.Option("--club", help="俱乐部 ID, 默认取配置 default_club。")
    ] = None,
    report_date: Annotated[
        str | None, typer.Option("--date", help="日报日期 YYYY-MM-DD, 默认今天。")
    ] = None,
    since_hours: Annotated[
        int | None, typer.Option("--since-hours", min=1, max=168, help="日报新闻时间窗小时数。")
    ] = None,
    outputs_dir: Annotated[str | None, typer.Option("--outputs-dir", help="输出目录。")] = None,
    config_dir: Annotated[str | None, typer.Option("--config-dir", help="配置文件目录。")] = None,
) -> None:
    """Build and render the daily report for a club."""
    job_id = ""
    try:
        bundle = load_config(_resolve_config_dir(config_dir))
        club_id = _require_club(club, bundle)
        date_value = (
            report_date or datetime.now(ZoneInfo(bundle.app.job.timezone)).date().isoformat()
        )
        hours = since_hours if since_hours is not None else bundle.app.job.lookback_hours
        since = datetime.now(UTC) - timedelta(hours=hours)
        outputs_root = Path(outputs_dir or bundle.app.paths.outputs)
        database_url = database_url_from_config(bundle.app)
        upgrade_to_head(database_url)
        session_factory = create_session_factory(create_engine(database_url))
        with session_factory() as session:
            jobs = JobRunRepository(session)
            job = jobs.create(
                club_id=club_id,
                config_version=str(bundle.schema_version),
                config_hash=config_hash(bundle),
                trigger="report",
            )
            jobs.start(job)
            stages = StageRunRepository(session)
            stage = stages.create(job_run_id=job.id, stage="report", ordering=1)
            stages.start(stage)
            snapshot = prepare_snapshot(
                session,
                bundle,
                club_id=club_id,
                business_date=date_value,
                since=since,
                source_run_id=job.id,
            )
            record, paths = build_daily_report(
                session,
                club_id=club_id,
                report_date=date_value,
                outputs_root=outputs_root,
                since=since,
                primary_subject_only=bundle.editorial.primary_subject_only,
                snapshot_payload=snapshot.payload,
            )
            # 迁移期兼容: report 同时产出新 Edition 与默认模板渲染, 旧 daily_reports 保留可读
            edition = compose_edition(
                session,
                club_id=club_id,
                business_date=date_value,
                since=since,
                outputs_root=outputs_root,
                profile_id=bundle.editorial.default_profile,
                source_run_id=job.id,
                authority_source_ids=_authority_sources(bundle),
                editorial=bundle.editorial,
                input_snapshot_id=snapshot.id,
            )
            default_template = next(
                (
                    profile.layout_template
                    for profile in bundle.editorial.profiles
                    if profile.id == bundle.editorial.default_profile
                ),
                "daily-clean",
            )
            edition_paths = render_edition_artifact(
                session,
                edition_id=edition.id,
                outputs_root=outputs_root,
                formats=("markdown", "html"),
                template_id=default_template,
                templates=bundle.editorial.templates,
            )
            stages.finish(
                stage,
                status=StageStatus.SUCCESS,
                stats={
                    "items": sum(len(v) for v in record.data["sections"].values()),
                    "edition": edition.id,
                },
            )
            jobs.finish(job, status=JobStatus.SUCCESS)
            job_id = job.id
            session.commit()
    except ConfigLoadError as exc:
        typer.secho(f"配置无效: {exc}", fg=typer.colors.RED, err=True)
        raise typer.Exit(code=2) from exc
    except Exception as exc:
        typer.secho(f"日报生成失败: {exc}", fg=typer.colors.RED, err=True)
        raise typer.Exit(code=2) from exc
    typer.secho(f"[OK] 日报生成完成: {date_value}", fg=typer.colors.GREEN)
    for name, path in paths.items():
        typer.echo(f"  {name}: {path}")
    if edition_paths:
        typer.secho(f"[OK] Edition 渲染完成: {edition.id}", fg=typer.colors.GREEN)
        for name, path in edition_paths.items():
            typer.echo(f"  edition-{name}: {path}")
    typer.echo(f"  Job: {job_id}")


@app.command("run")
def run_cmd(
    club: Annotated[
        str | None, typer.Option("--club", help="俱乐部 ID, 默认取配置 default_club。")
    ] = None,
    report_date: Annotated[
        str | None, typer.Option("--date", help="日报日期 YYYY-MM-DD, 默认今天。")
    ] = None,
    since_hours: Annotated[
        int | None, typer.Option("--since-hours", min=1, max=168, help="采集窗口小时数。")
    ] = None,
    resume_from: Annotated[
        str | None, typer.Option("--resume-from", help="从指定阶段开始 (collect/normalize/...)。")
    ] = None,
    dry_run: Annotated[bool, typer.Option("--dry-run", help="运行但不提交结果。")] = False,
    outputs_dir: Annotated[str | None, typer.Option("--outputs-dir", help="输出目录。")] = None,
    config_dir: Annotated[str | None, typer.Option("--config-dir", help="配置文件目录。")] = None,
) -> None:
    """Run the full pipeline under a job lock."""
    if resume_from is not None and resume_from not in STAGES:
        typer.secho(f"未知阶段: {resume_from}", fg=typer.colors.RED, err=True)
        raise typer.Exit(code=2)
    try:
        bundle = load_config(_resolve_config_dir(config_dir))
        club_id = _require_club(club, bundle)
        date_value = (
            report_date or datetime.now(ZoneInfo(bundle.app.job.timezone)).date().isoformat()
        )
        hours = since_hours if since_hours is not None else bundle.app.job.lookback_hours
        since = datetime.now(UTC) - timedelta(hours=hours)
        outputs_root = Path(outputs_dir or bundle.app.paths.outputs)
        database_url = database_url_from_config(bundle.app)
        upgrade_to_head(database_url)
        session_factory = create_session_factory(create_engine(database_url))
        result = run_pipeline(
            bundle=bundle,
            club_id=club_id,
            since=since,
            report_date=date_value,
            session_factory=session_factory,
            outputs_root=outputs_root,
            resume_from=resume_from,
            dry_run=dry_run,
            config_dir=_resolve_config_dir(config_dir),
        )
    except ConfigLoadError as exc:
        typer.secho(f"配置无效: {exc}", fg=typer.colors.RED, err=True)
        raise typer.Exit(code=2) from exc
    except Exception as exc:
        typer.secho(f"运行失败: {exc}", fg=typer.colors.RED, err=True)
        raise typer.Exit(code=2) from exc
    typer.secho(
        f"[{result.status.value.upper()}] 流水线完成",
        fg=typer.colors.GREEN if result.status != JobStatus.FAILED else typer.colors.RED,
    )
    for outcome in result.stages:
        state = "ok " if outcome.ok else "ERR"
        typer.echo(f"  {state} {outcome.name:<10} {outcome.seconds:.1f}s")
    typer.echo(f"  执行报告: {result.execution_report}")
    if result.status == JobStatus.FAILED:
        raise typer.Exit(code=2)


@app.command("locks")
def locks_cmd(
    config_dir: Annotated[str | None, typer.Option("--config-dir", help="配置文件目录。")] = None,
) -> None:
    """List active job locks."""
    try:
        bundle = load_config(_resolve_config_dir(config_dir))
        database_url = database_url_from_config(bundle.app)
        upgrade_to_head(database_url)
        session_factory = create_session_factory(create_engine(database_url))
        with session_factory() as session:
            locks = list(session.scalars(select(JobLockRecord)))
    except ConfigLoadError as exc:
        typer.secho(f"配置无效: {exc}", fg=typer.colors.RED, err=True)
        raise typer.Exit(code=2) from exc
    if not locks:
        typer.echo("无活动锁")
        return
    for lock in locks:
        typer.echo(f"  {lock.lock_key} run={lock.run_id} expires={lock.expires_at.isoformat()}")


@app.command("evaluate")
def evaluate_cmd(
    gold: Annotated[Path, typer.Option("--gold", help="Gold Set JSON 文件路径。")],
    club: Annotated[
        str | None, typer.Option("--club", help="俱乐部 ID, 默认取配置 default_club。")
    ] = None,
    report_date: Annotated[
        str | None, typer.Option("--date", help="评测日期 YYYY-MM-DD, 默认今天。")
    ] = None,
    config_dir: Annotated[str | None, typer.Option("--config-dir", help="配置文件目录。")] = None,
) -> None:
    """Record a daily human evaluation and compare against targets."""
    try:
        bundle = load_config(_resolve_config_dir(config_dir))
        club_id = _require_club(club, bundle)
        date_value = (
            report_date or datetime.now(ZoneInfo(bundle.app.job.timezone)).date().isoformat()
        )
        payload = json.loads(gold.read_text(encoding="utf-8"))
        inputs = EvaluationInputs(
            gold_count=int(payload["gold_count"]),
            captured_count=int(payload["captured_count"]),
            overlaps=int(payload["overlaps"]),
            duplicate_story_count=int(payload.get("duplicate_story_count", 0)),
            fact_errors=int(payload.get("fact_errors", 0)),
            serious_errors=int(payload.get("serious_errors", 0)),
            note=payload.get("note"),
        )
        metrics = compute_metrics(inputs)
        database_url = database_url_from_config(bundle.app)
        upgrade_to_head(database_url)
        session_factory = create_session_factory(create_engine(database_url))
        with session_factory() as session:
            save_evaluation(
                session, club_id=club_id, report_date=date_value, inputs=inputs, metrics=metrics
            )
            session.commit()
    except ConfigLoadError as exc:
        typer.secho(f"配置无效: {exc}", fg=typer.colors.RED, err=True)
        raise typer.Exit(code=2) from exc
    except Exception as exc:
        typer.secho(f"评测失败: {exc}", fg=typer.colors.RED, err=True)
        raise typer.Exit(code=2) from exc
    typer.secho(f"[OK] 已记录 {date_value} 评测", fg=typer.colors.GREEN)
    _print_metrics_vs_targets(metrics, inputs, bundle.quality.targets)


@app.command("quality")
def quality_cmd(
    club: Annotated[
        str | None, typer.Option("--club", help="俱乐部 ID, 默认取配置 default_club。")
    ] = None,
    config_dir: Annotated[str | None, typer.Option("--config-dir", help="配置文件目录。")] = None,
) -> None:
    """Show the latest shadow-run quality evaluation."""
    try:
        bundle = load_config(_resolve_config_dir(config_dir))
        club_id = _require_club(club, bundle)
        database_url = database_url_from_config(bundle.app)
        upgrade_to_head(database_url)
        session_factory = create_session_factory(create_engine(database_url))
        with session_factory() as session:
            record = latest_evaluation(session, club_id=club_id)
    except ConfigLoadError as exc:
        typer.secho(f"配置无效: {exc}", fg=typer.colors.RED, err=True)
        raise typer.Exit(code=2) from exc
    if record is None:
        typer.echo("暂无评测记录")
        return
    typer.echo(f"最新评测: {record.report_date}")
    typer.echo(
        f"  Recall={record.recall:.2%} Precision={record.precision:.2%} "
        f"Duplicate={record.duplicate_rate:.2%} FactErrors={record.fact_error_rate:.2%} "
        f"Serious={record.serious_errors}"
    )


def _print_metrics_vs_targets(
    metrics: dict[str, float], inputs: EvaluationInputs, targets: QualityTargets
) -> None:
    checks = [
        (
            f"Recall {metrics['recall']:.2%} >= {targets.recall:.0%}",
            metrics["recall"] >= targets.recall,
        ),
        (
            f"Serious errors {inputs.serious_errors} == {targets.serious_errors}",
            inputs.serious_errors <= targets.serious_errors,
        ),
        (
            f"Duplicate rate {metrics['duplicate_rate']:.2%} <= {targets.duplicate_story_rate:.0%}",
            metrics["duplicate_rate"] <= targets.duplicate_story_rate,
        ),
        (f"Fact error rate {metrics['fact_error_rate']:.2%} == 0", metrics["fact_error_rate"] == 0),
    ]
    for label, passed in checks:
        mark = "PASS" if passed else "FAIL"
        color = typer.colors.GREEN if passed else typer.colors.RED
        typer.secho(f"  [{mark}] {label}", fg=color)


@app.command("progress")
def progress_cmd(
    club: Annotated[
        str | None, typer.Option("--club", help="俱乐部 ID, 默认取配置 default_club。")
    ] = None,
    report_date: Annotated[
        str | None, typer.Option("--date", help="日报日期 YYYY-MM-DD, 默认今天。")
    ] = None,
    outputs_dir: Annotated[str | None, typer.Option("--outputs-dir", help="输出目录。")] = None,
    config_dir: Annotated[str | None, typer.Option("--config-dir", help="配置文件目录。")] = None,
) -> None:
    """查看当前流水线采集进度。"""
    try:
        bundle = load_config(_resolve_config_dir(config_dir))
        _require_club(club, bundle)
        date_value = (
            report_date or datetime.now(ZoneInfo(bundle.app.job.timezone)).date().isoformat()
        )
        outputs_root = Path(outputs_dir or bundle.app.paths.outputs)
        progress_path = outputs_root / date_value / "inter" / "progress.json"
    except ConfigLoadError as exc:
        typer.secho(f"配置无效: {exc}", fg=typer.colors.RED, err=True)
        raise typer.Exit(code=2) from exc
    if not progress_path.is_file():
        typer.echo("暂无进行中的任务进度")
        return
    payload = json.loads(progress_path.read_text(encoding="utf-8"))
    stage = payload.get("stage") or "-"
    index = payload.get("stage_index", 0)
    total = payload.get("stage_total", 0)
    typer.echo(f"当前阶段: {stage} ({index}/{total})")
    for source in payload.get("sources", []):
        mark = {"success": "ok", "failed": "ERR", "running": "RUN", "pending": "--"}.get(
            source.get("status"), "??"
        )
        items = source.get("items", 0)
        error = f" ({source.get('error')})" if source.get("error") else ""
        typer.echo(f"  {mark} {source.get('source_id')} 采集 {items} 条{error}")
    typer.echo(f"更新时间: {payload.get('updated_at')}")


@app.command("edit")
def edit_cmd(
    club: Annotated[
        str | None, typer.Option("--club", help="俱乐部 ID, 默认取配置 default_club。")
    ] = None,
    config_dir: Annotated[str | None, typer.Option("--config-dir", help="配置文件目录。")] = None,
) -> None:
    """使用 config/ai.yaml 配置的后端对已选中 Story 做中文翻译/润色。"""
    summary = EditSummary(edited=0)
    job_id = ""
    try:
        bundle = load_config(_resolve_config_dir(config_dir))
        club_id = _require_club(club, bundle)
        database_url = database_url_from_config(bundle.app)
        upgrade_to_head(database_url)
        session_factory = create_session_factory(create_engine(database_url))
        provider = build_polish_provider(
            bundle.ai.for_translation(),
            system_prompt=resolve_polish_system_prompt(bundle.prompts),
        )
        with session_factory() as session:
            jobs = JobRunRepository(session)
            job = jobs.create(
                club_id=club_id,
                config_version=str(bundle.schema_version),
                config_hash=config_hash(bundle),
                trigger="edit",
            )
            jobs.start(job)
            stages = StageRunRepository(session)
            stage = stages.create(job_run_id=job.id, stage="edit", ordering=1)
            stages.start(stage)
            summary = edit_stories(
                session,
                club_id=club_id,
                provider=provider,
                target_language=bundle.ai.target_language,
                club=next(club for club in bundle.clubs if club.id == club_id),
                primary_subject_only=bundle.editorial.primary_subject_only,
            )
            stages.finish(
                stage,
                status=StageStatus.SUCCESS,
                stats={"edited": summary.edited, "failed": summary.failed},
            )
            jobs.finish(job, status=JobStatus.SUCCESS)
            job_id = job.id
            session.commit()
    except ConfigLoadError as exc:
        typer.secho(f"配置无效: {exc}", fg=typer.colors.RED, err=True)
        raise typer.Exit(code=2) from exc
    except Exception as exc:
        typer.secho(f"编辑失败: {exc}", fg=typer.colors.RED, err=True)
        raise typer.Exit(code=2) from exc
    typer.secho(
        f"[OK] 编辑完成: 处理 {summary.edited} 个 Story, 失败 {summary.failed} 篇 "
        f"(provider={bundle.ai.for_translation().provider})",
        fg=typer.colors.GREEN,
    )
    for detail in summary.failure_details[:8]:
        typer.echo(f"  [失败] {detail}")
    typer.echo(f"  Job: {job_id}")


@app.command("compose")
def compose_cmd(
    club: Annotated[
        str | None, typer.Option("--club", help="俱乐部 ID, 默认取配置 default_club。")
    ] = None,
    report_date: Annotated[
        str | None, typer.Option("--date", help="业务日期 YYYY-MM-DD, 默认今天。")
    ] = None,
    since_hours: Annotated[
        int | None, typer.Option("--since-hours", min=1, max=168, help="采集时间窗小时数。")
    ] = None,
    profile: Annotated[
        str | None, typer.Option("--profile", help="EditionProfile ID, 默认取配置默认。")
    ] = None,
    profile_version: Annotated[str, typer.Option("--profile-version", help="Profile 版本。")] = "1",
    input_snapshot_id: Annotated[
        str, typer.Option("--input-snapshot", help="输入快照 ID。")
    ] = "latest",
    as_of: Annotated[
        str | None,
        typer.Option("--as-of", help="历史重放可见数据上限 (ISO 时间)。"),
    ] = None,
    input_run: Annotated[
        str | None,
        typer.Option("--input-run", help="复用指定运行的最后输入快照。"),
    ] = None,
    outputs_dir: Annotated[str | None, typer.Option("--outputs-dir", help="输出目录。")] = None,
    config_dir: Annotated[str | None, typer.Option("--config-dir", help="配置文件目录。")] = None,
) -> None:
    """Phase 11: 从已评分 Story 生成 EditionSpec。"""
    job_id = ""
    try:
        bundle = load_config(_resolve_config_dir(config_dir))
        club_id = _require_club(club, bundle)
        profile_id = profile or bundle.editorial.default_profile
        date_value = (
            report_date or datetime.now(ZoneInfo(bundle.app.job.timezone)).date().isoformat()
        )
        hours = since_hours if since_hours is not None else bundle.app.job.lookback_hours
        since = datetime.now(UTC) - timedelta(hours=hours)
        outputs_root = Path(outputs_dir or bundle.app.paths.outputs)
        database_url = database_url_from_config(bundle.app)
        upgrade_to_head(database_url)
        session_factory = create_session_factory(create_engine(database_url))
        with session_factory() as session:
            jobs = JobRunRepository(session)
            job = jobs.create(
                club_id=club_id,
                config_version=str(bundle.schema_version),
                config_hash=config_hash(bundle),
                trigger="compose",
            )
            jobs.start(job)
            stages = StageRunRepository(session)
            stage = stages.create(job_run_id=job.id, stage="compose", ordering=1)
            stages.start(stage)
            snapshot = prepare_snapshot(
                session,
                bundle,
                club_id=club_id,
                business_date=date_value,
                since=since,
                input_snapshot_id=input_snapshot_id,
                as_of=datetime.fromisoformat(as_of) if as_of else None,
                input_run_id=input_run,
                source_run_id=job.id,
            )
            edition = compose_edition(
                session,
                club_id=club_id,
                business_date=date_value,
                since=since,
                outputs_root=outputs_root,
                profile_id=profile_id,
                profile_version=profile_version,
                input_snapshot_id=snapshot.id,
                config_hash=config_hash(bundle),
                as_of=datetime.fromisoformat(as_of) if as_of else None,
                input_run_id=input_run,
                source_run_id=job.id,
                authority_source_ids=_authority_sources(bundle),
                editorial=bundle.editorial,
            )
            stages.finish(stage, status=StageStatus.SUCCESS, stats={"edition": edition.id})
            jobs.finish(job, status=JobStatus.SUCCESS)
            job_id = job.id
            session.commit()
    except ConfigLoadError as exc:
        typer.secho(f"配置无效: {exc}", fg=typer.colors.RED, err=True)
        raise typer.Exit(code=2) from exc
    except Exception as exc:
        typer.secho(f"compose 失败: {exc}", fg=typer.colors.RED, err=True)
        raise typer.Exit(code=2) from exc
    typer.secho(f"[OK] 已生成 Edition: {edition.id}", fg=typer.colors.GREEN)
    typer.echo(f"  Job: {job_id}")


@app.command("render")
def render_cmd(
    edition_id: Annotated[str, typer.Argument(help="Edition ID。")],
    format_: Annotated[str, typer.Option("--format", help="输出格式 markdown|html。")] = "markdown",
    template: Annotated[str, typer.Option("--template", help="模板 ID。")] = "daily-clean",
    outputs_dir: Annotated[str | None, typer.Option("--outputs-dir", help="输出目录。")] = None,
    config_dir: Annotated[str | None, typer.Option("--config-dir", help="配置文件目录。")] = None,
) -> None:
    """Phase 11: 把 EditionSpec 确定性渲染为指定格式。"""
    if format_ not in ("markdown", "html"):
        typer.secho(f"不支持的格式: {format_}", fg=typer.colors.RED, err=True)
        raise typer.Exit(code=2)
    try:
        bundle = load_config(_resolve_config_dir(config_dir))
        outputs_root = Path(outputs_dir or bundle.app.paths.outputs)
        database_url = database_url_from_config(bundle.app)
        upgrade_to_head(database_url)
        session_factory = create_session_factory(create_engine(database_url))
        with session_factory() as session:
            paths = render_edition_artifact(
                session,
                edition_id=edition_id,
                outputs_root=outputs_root,
                formats=(format_,),
                template_id=template,
                templates=bundle.editorial.templates,
            )
            session.commit()
    except ConfigLoadError as exc:
        typer.secho(f"配置无效: {exc}", fg=typer.colors.RED, err=True)
        raise typer.Exit(code=2) from exc
    except Exception as exc:
        typer.secho(f"render 失败: {exc}", fg=typer.colors.RED, err=True)
        raise typer.Exit(code=2) from exc
    for fmt, path in paths.items():
        typer.echo(f"  {fmt}: {path}")


@app.command("snapshots")
def snapshots_cmd(
    club: Annotated[
        str | None, typer.Option("--club", help="俱乐部 ID, 默认取配置 default_club。")
    ] = None,
    report_date: Annotated[
        str | None, typer.Option("--date", help="业务日期 YYYY-MM-DD, 默认今天。")
    ] = None,
    limit: Annotated[int, typer.Option("--limit", min=1, max=100)] = 10,
    config_dir: Annotated[str | None, typer.Option("--config-dir", help="配置文件目录。")] = None,
) -> None:
    """列出可用输入快照, 供 compose 历史重放使用。"""
    try:
        bundle = load_config(_resolve_config_dir(config_dir))
        club_id = _require_club(club, bundle)
        date_value = (
            report_date or datetime.now(ZoneInfo(bundle.app.job.timezone)).date().isoformat()
        )
        database_url = database_url_from_config(bundle.app)
        upgrade_to_head(database_url)
        session_factory = create_session_factory(create_engine(database_url))
        with session_factory() as session:
            rows = list(
                session.scalars(
                    select(InputSnapshotRecord)
                    .where(
                        InputSnapshotRecord.club_id == club_id,
                        InputSnapshotRecord.business_date == date_value,
                    )
                    .order_by(InputSnapshotRecord.created_at.desc())
                    .limit(limit)
                )
            )
    except ConfigLoadError as exc:
        typer.secho(f"配置无效: {exc}", fg=typer.colors.RED, err=True)
        raise typer.Exit(code=2) from exc
    if not rows:
        typer.echo("暂无输入快照")
        return
    typer.echo(f"俱乐部 {club_id} 业务日期 {date_value} 的输入快照:")
    for row in rows:
        items = len(row.payload.get("items", []))
        as_of = row.as_of.isoformat() if row.as_of else "-"
        typer.echo(
            f"  {row.id}  items={items}  as_of={as_of}  run={row.source_run_id or '-'}  "
            f"hash={row.content_hash[:12]}"
        )


@app.command("classify")
def classify_cmd(
    club: Annotated[
        str | None, typer.Option("--club", help="俱乐部 ID, 默认取配置 default_club。")
    ] = None,
    config_dir: Annotated[str | None, typer.Option("--config-dir", help="配置文件目录。")] = None,
) -> None:
    """Phase 13: 对 Story 做确定性分类(类别/球队范围/主题)。"""
    classified = 0
    try:
        bundle = load_config(_resolve_config_dir(config_dir))
        club_id = _require_club(club, bundle)
        database_url = database_url_from_config(bundle.app)
        upgrade_to_head(database_url)
        session_factory = create_session_factory(create_engine(database_url))
        with session_factory() as session:
            classified = classify_stories(
                session,
                club_id=club_id,
                rules=bundle.classification,
                authority_source_ids=_authority_sources(bundle),
            )
            session.commit()
    except ConfigLoadError as exc:
        typer.secho(f"配置无效: {exc}", fg=typer.colors.RED, err=True)
        raise typer.Exit(code=2) from exc
    except Exception as exc:
        typer.secho(f"分类失败: {exc}", fg=typer.colors.RED, err=True)
        raise typer.Exit(code=2) from exc
    typer.secho(f"[OK] 分类完成: 处理 {classified} 个 Story", fg=typer.colors.GREEN)


@app.command("context")
def context_cmd(
    club: Annotated[
        str | None, typer.Option("--club", help="俱乐部 ID, 默认取配置 default_club。")
    ] = None,
    report_date: Annotated[
        str | None, typer.Option("--date", help="业务日期 YYYY-MM-DD, 默认今天。")
    ] = None,
    override: Annotated[
        str | None, typer.Option("--override", help="人工覆盖的 Context ID。")
    ] = None,
    weight: Annotated[
        float | None, typer.Option("--weight", min=0.0, max=1.0, help="覆盖权重 0-1。")
    ] = None,
    operator: Annotated[
        str | None, typer.Option("--operator", help="操作者标识(必填, 人工覆盖时)。")
    ] = None,
    reason: Annotated[str | None, typer.Option("--reason", help="覆盖原因。")] = None,
    config_dir: Annotated[str | None, typer.Option("--config-dir", help="配置文件目录。")] = None,
) -> None:
    """Phase 13: 计算可叠加 Editorial Context; --override 可人工覆盖。"""
    try:
        bundle = load_config(_resolve_config_dir(config_dir))
        club_id = _require_club(club, bundle)
        date_value = (
            report_date or datetime.now(ZoneInfo(bundle.app.job.timezone)).date().isoformat()
        )
        database_url = database_url_from_config(bundle.app)
        upgrade_to_head(database_url)
        session_factory = create_session_factory(create_engine(database_url))
        with session_factory() as session:
            if override is not None:
                if not operator:
                    typer.secho("人工覆盖需要 --operator", fg=typer.colors.RED, err=True)
                    raise typer.Exit(code=2)
                apply_context_override(
                    session,
                    club_id=club_id,
                    business_date=date_value,
                    context_id=override,
                    weight=weight if weight is not None else 1.0,
                    operator=operator,
                    reason=reason,
                    rules=bundle.contexts,
                )
            rows = build_editorial_contexts(
                session,
                club_id=club_id,
                business_date=date_value,
                rules=bundle.contexts,
                match_rules=bundle.match,
            )
            session.commit()
    except ConfigLoadError as exc:
        typer.secho(f"配置无效: {exc}", fg=typer.colors.RED, err=True)
        raise typer.Exit(code=2) from exc
    except Exception as exc:
        typer.secho(f"Context 计算失败: {exc}", fg=typer.colors.RED, err=True)
        raise typer.Exit(code=2) from exc
    typer.secho(f"[OK] Context 已更新: {date_value}", fg=typer.colors.GREEN)
    for row in sorted(rows, key=lambda r: -r.weight):
        fixture = row.evidence.get("fixture") or {}
        source = fixture.get("source") or row.evidence.get("source", "-")
        extra = f" fixture={fixture.get('fixture_id', '')[:8]}" if fixture else ""
        typer.echo(f"  {row.context_id:<22} weight={row.weight:.2f} source={source}{extra}")


@app.command("rank")
def rank_cmd(
    club: Annotated[
        str | None, typer.Option("--club", help="俱乐部 ID, 默认取配置 default_club。")
    ] = None,
    report_date: Annotated[
        str | None, typer.Option("--date", help="业务日期 YYYY-MM-DD, 默认今天。")
    ] = None,
    config_dir: Annotated[str | None, typer.Option("--config-dir", help="配置文件目录。")] = None,
) -> None:
    """Phase 13: 分类→Context→排序, 生成可解释 RankDecision。"""
    ranked = 0
    try:
        bundle = load_config(_resolve_config_dir(config_dir))
        club_id = _require_club(club, bundle)
        date_value = (
            report_date or datetime.now(ZoneInfo(bundle.app.job.timezone)).date().isoformat()
        )
        database_url = database_url_from_config(bundle.app)
        upgrade_to_head(database_url)
        session_factory = create_session_factory(create_engine(database_url))
        with session_factory() as session:
            classify_stories(
                session,
                club_id=club_id,
                rules=bundle.classification,
                authority_source_ids=_authority_sources(bundle),
            )
            build_editorial_contexts(
                session,
                club_id=club_id,
                business_date=date_value,
                rules=bundle.contexts,
                match_rules=bundle.match,
            )
            ranked = rank_stories(
                session,
                club_id=club_id,
                business_date=date_value,
                ranking=bundle.ranking,
                editorial=bundle.editorial,
                authority_source_ids=_authority_sources(bundle),
            )
            session.commit()
    except ConfigLoadError as exc:
        typer.secho(f"配置无效: {exc}", fg=typer.colors.RED, err=True)
        raise typer.Exit(code=2) from exc
    except Exception as exc:
        typer.secho(f"排序失败: {exc}", fg=typer.colors.RED, err=True)
        raise typer.Exit(code=2) from exc
    typer.secho(f"[OK] 排序完成: {ranked} 条 RankDecision ({date_value})", fg=typer.colors.GREEN)


@app.command("review")
def review_cmd(
    club: Annotated[
        str | None, typer.Option("--club", help="俱乐部 ID, 默认取配置 default_club。")
    ] = None,
    report_date: Annotated[
        str | None, typer.Option("--date", help="业务日期 YYYY-MM-DD, 默认今天。")
    ] = None,
    list_only: Annotated[bool, typer.Option("--list", help="列出当日人工动作。")] = False,
    story: Annotated[str | None, typer.Option("--story", help="Story ID(新增动作时必填)。")] = None,
    action: Annotated[
        str | None, typer.Option("--action", help="pin|boost|demote|hide|change-module|reset。")
    ] = None,
    module: Annotated[str | None, typer.Option("--module", help="change-module 目标模块。")] = None,
    reason: Annotated[str | None, typer.Option("--reason", help="操作原因。")] = None,
    operator: Annotated[str | None, typer.Option("--operator", help="操作者标识。")] = None,
    config_dir: Annotated[str | None, typer.Option("--config-dir", help="配置文件目录。")] = None,
) -> None:
    """Phase 13: 记录/列出人工编辑动作(置顶/降权/隐藏/改模块)。"""
    try:
        bundle = load_config(_resolve_config_dir(config_dir))
        club_id = _require_club(club, bundle)
        date_value = (
            report_date or datetime.now(ZoneInfo(bundle.app.job.timezone)).date().isoformat()
        )
        database_url = database_url_from_config(bundle.app)
        upgrade_to_head(database_url)
        session_factory = create_session_factory(create_engine(database_url))
        with session_factory() as session:
            if list_only:
                rows = list_review_actions(session, club_id=club_id, business_date=date_value)
            else:
                if not story or not action:
                    typer.secho("新增动作需要 --story 与 --action", fg=typer.colors.RED, err=True)
                    raise typer.Exit(code=2)
                if not operator:
                    typer.secho("新增动作需要 --operator", fg=typer.colors.RED, err=True)
                    raise typer.Exit(code=2)
                rows = [
                    add_review_action(
                        session,
                        club_id=club_id,
                        business_date=date_value,
                        story_id=story,
                        action=action,
                        module_id=module,
                        reason=reason,
                        operator=operator,
                    )
                ]
            session.commit()
    except ConfigLoadError as exc:
        typer.secho(f"配置无效: {exc}", fg=typer.colors.RED, err=True)
        raise typer.Exit(code=2) from exc
    except Exception as exc:
        typer.secho(f"review 失败: {exc}", fg=typer.colors.RED, err=True)
        raise typer.Exit(code=2) from exc
    for row in rows:
        typer.echo(
            f"  {row.story_id} {row.action} module={row.module_id or '-'} "
            f"operator={row.operator or '-'} reason={row.reason or '-'}"
        )


@app.command("transfer")
def transfer_cmd(
    club: Annotated[
        str | None, typer.Option("--club", help="俱乐部 ID, 默认取配置 default_club。")
    ] = None,
    report_date: Annotated[
        str | None, typer.Option("--date", help="业务日期 YYYY-MM-DD, 默认今天。")
    ] = None,
    list_only: Annotated[bool, typer.Option("--list", help="列出转会 Case 与最新概率。")] = False,
    config_dir: Annotated[str | None, typer.Option("--config-dir", help="配置文件目录。")] = None,
) -> None:
    """Phase 14: 抽取转会 Claim、推进 Case 并生成概率快照。"""
    created = 0
    try:
        bundle = load_config(_resolve_config_dir(config_dir))
        club_id = _require_club(club, bundle)
        date_value = (
            report_date or datetime.now(ZoneInfo(bundle.app.job.timezone)).date().isoformat()
        )
        database_url = database_url_from_config(bundle.app)
        upgrade_to_head(database_url)
        session_factory = create_session_factory(create_engine(database_url))
        with session_factory() as session:
            classify_stories(
                session,
                club_id=club_id,
                rules=bundle.classification,
                authority_source_ids=_authority_sources(bundle),
            )
            created = extract_transfer_claims(
                session,
                club_id=club_id,
                business_date=date_value,
                rules=bundle.transfers,
            )
            cases = list_cases(session, club_id=club_id)
            for case in cases:
                compute_probability(session, case_id=case.id, rules=bundle.transfers)
            session.commit()
    except ConfigLoadError as exc:
        typer.secho(f"配置无效: {exc}", fg=typer.colors.RED, err=True)
        raise typer.Exit(code=2) from exc
    except Exception as exc:
        typer.secho(f"转会抽取失败: {exc}", fg=typer.colors.RED, err=True)
        raise typer.Exit(code=2) from exc
    typer.secho(f"[OK] 转会 Claim 抽取完成: 新建 {created} 条", fg=typer.colors.GREEN)
    if list_only:
        with session_factory() as session:
            for case in list_cases(session, club_id=club_id):
                latest = session.scalar(
                    select(TransferProbabilitySnapshotRecord)
                    .where(TransferProbabilitySnapshotRecord.case_id == case.id)
                    .order_by(TransferProbabilitySnapshotRecord.created_at.desc())
                    .limit(1)
                )
                prob = (
                    f"{latest.probability:.0%} "
                    f"[{latest.interval_low:.0%}-{latest.interval_high:.0%}]"
                    if latest
                    else "-"
                )
                claims = session.scalar(
                    select(func.count())
                    .select_from(TransferClaimRecord)
                    .where(TransferClaimRecord.case_id == case.id)
                )
                typer.echo(
                    f"  {case.player_name:<24} {case.direction:<4} stage={case.current_stage:<14} "
                    f"prob={prob} claims={claims}"
                )


@app.command("transfer-outcome")
def transfer_outcome_cmd(
    claim: Annotated[str, typer.Option("--claim", help="Claim ID。")],
    outcome: Annotated[
        str, typer.Option("--outcome", help="confirmed|refuted|aborted_external|...")
    ],
    operator: Annotated[str, typer.Option("--operator", help="核验人标识。")],
    reason: Annotated[str | None, typer.Option("--reason", help="核验说明。")] = None,
    config_dir: Annotated[str | None, typer.Option("--config-dir", help="配置文件目录。")] = None,
) -> None:
    """Phase 14: 记录 Claim 人工核验结果(外因中止不处罚来源)。"""
    try:
        bundle = load_config(_resolve_config_dir(config_dir))
        database_url = database_url_from_config(bundle.app)
        upgrade_to_head(database_url)
        session_factory = create_session_factory(create_engine(database_url))
        with session_factory() as session:
            record = record_outcome(
                session,
                claim_id=claim,
                outcome_type=outcome,
                operator=operator,
                reason=reason,
            )
            session.commit()
    except ConfigLoadError as exc:
        typer.secho(f"配置无效: {exc}", fg=typer.colors.RED, err=True)
        raise typer.Exit(code=2) from exc
    except Exception as exc:
        typer.secho(f"Outcome 记录失败: {exc}", fg=typer.colors.RED, err=True)
        raise typer.Exit(code=2) from exc
    typer.secho(f"[OK] 已记录 Outcome: {record.outcome_type}", fg=typer.colors.GREEN)


@discovery_app.command("scan")
def discovery_scan_cmd(
    club: Annotated[
        str | None, typer.Option("--club", help="俱乐部 ID, 默认取配置 default_club。")
    ] = None,
    limit: Annotated[int, typer.Option("--limit", min=1, max=2000)] = 200,
    config_dir: Annotated[str | None, typer.Option("--config-dir", help="配置文件目录。")] = None,
) -> None:
    """从已启用文章外链扫描候选域名。"""
    try:
        bundle = load_config(_resolve_config_dir(config_dir))
        club_id = _require_club(club, bundle)
        database_url = database_url_from_config(bundle.app)
        upgrade_to_head(database_url)
        session_factory = create_session_factory(create_engine(database_url))
        with session_factory() as session:
            created = scan_source_candidates(session, club_id=club_id, limit_items=limit)
            session.commit()
    except ConfigLoadError as exc:
        typer.secho(f"配置无效: {exc}", fg=typer.colors.RED, err=True)
        raise typer.Exit(code=2) from exc
    typer.secho(f"[OK] 扫描完成: 新增 {created} 个候选", fg=typer.colors.GREEN)


@discovery_app.command("list")
def discovery_list_cmd(
    club: Annotated[
        str | None, typer.Option("--club", help="俱乐部 ID, 默认取配置 default_club。")
    ] = None,
    status: Annotated[str | None, typer.Option("--status", help="按状态过滤。")] = None,
    config_dir: Annotated[str | None, typer.Option("--config-dir", help="配置文件目录。")] = None,
) -> None:
    """列出信源候选。"""
    try:
        bundle = load_config(_resolve_config_dir(config_dir))
        club_id = _require_club(club, bundle)
        database_url = database_url_from_config(bundle.app)
        upgrade_to_head(database_url)
        session_factory = create_session_factory(create_engine(database_url))
        with session_factory() as session:
            rows = list_candidates(session, club_id=club_id, status=status)
    except ConfigLoadError as exc:
        typer.secho(f"配置无效: {exc}", fg=typer.colors.RED, err=True)
        raise typer.Exit(code=2) from exc
    if not rows:
        typer.echo("暂无候选")
        return
    for row in rows:
        typer.echo(
            f"  {row.id[:8]} {row.kind:<8} {row.name:<40} status={row.status:<12} "
            f"method={row.discovery_method}"
        )


@discovery_app.command("add")
def discovery_add_cmd(
    name: Annotated[str, typer.Option("--name", help="域名或账号名。")],
    operator: Annotated[str, typer.Option("--operator", help="提交人标识。")],
    kind: Annotated[str, typer.Option("--kind", help="domain|account。")] = "domain",
    homepage: Annotated[str | None, typer.Option("--homepage", help="主页 URL。")] = None,
    club: Annotated[
        str | None, typer.Option("--club", help="俱乐部 ID, 默认取配置 default_club。")
    ] = None,
    config_dir: Annotated[str | None, typer.Option("--config-dir", help="配置文件目录。")] = None,
) -> None:
    """人工提交信源候选。"""
    try:
        bundle = load_config(_resolve_config_dir(config_dir))
        club_id = _require_club(club, bundle)
        database_url = database_url_from_config(bundle.app)
        upgrade_to_head(database_url)
        session_factory = create_session_factory(create_engine(database_url))
        with session_factory() as session:
            candidate = add_candidate(
                session,
                club_id=club_id,
                name=name,
                kind=kind,
                operator=operator,
                homepage_url=homepage,
            )
            session.commit()
    except ConfigLoadError as exc:
        typer.secho(f"配置无效: {exc}", fg=typer.colors.RED, err=True)
        raise typer.Exit(code=2) from exc
    typer.secho(f"[OK] 候选已记录: {candidate.id}", fg=typer.colors.GREEN)


@discovery_app.command("approve")
def discovery_approve_cmd(
    candidate: Annotated[str, typer.Option("--candidate", help="候选 ID。")],
    operator: Annotated[str, typer.Option("--operator", help="审批人标识。")],
    dossier: Annotated[
        str | None, typer.Option("--dossier", help="Dossier 结论(未录入时必填)。")
    ] = None,
    config_dir: Annotated[str | None, typer.Option("--config-dir", help="配置文件目录。")] = None,
) -> None:
    """审批候选: 必须先完成 Dossier, 批准后仍需 Git 变更 sources.yaml 才启用。"""
    try:
        bundle = load_config(_resolve_config_dir(config_dir))
        database_url = database_url_from_config(bundle.app)
        upgrade_to_head(database_url)
        session_factory = create_session_factory(create_engine(database_url))
        with session_factory() as session:
            row = approve_candidate(
                session,
                candidate_id=candidate,
                operator=operator,
                dossier_value=dossier,
            )
            session.commit()
    except ConfigLoadError as exc:
        typer.secho(f"配置无效: {exc}", fg=typer.colors.RED, err=True)
        raise typer.Exit(code=2) from exc
    except ValueError as exc:
        typer.secho(str(exc), fg=typer.colors.RED, err=True)
        raise typer.Exit(code=2) from exc
    typer.secho(
        f"[OK] 候选已批准: {row.name} (启用需 Git 变更 sources.yaml)", fg=typer.colors.GREEN
    )


@app.command("reliability")
def reliability_cmd(
    club: Annotated[
        str | None, typer.Option("--club", help="俱乐部 ID, 默认取配置 default_club。")
    ] = None,
    list_only: Annotated[bool, typer.Option("--list", help="只列出最新快照。")] = False,
    days: Annotated[int, typer.Option("--days", help="展示窗口天数。")] = 30,
    config_dir: Annotated[str | None, typer.Option("--config-dir", help="配置文件目录。")] = None,
) -> None:
    """Phase 15: 计算/查看 Reporter/Organization 可靠度快照。"""
    try:
        bundle = load_config(_resolve_config_dir(config_dir))
        club_id = _require_club(club, bundle)
        database_url = database_url_from_config(bundle.app)
        upgrade_to_head(database_url)
        session_factory = create_session_factory(create_engine(database_url))
        with session_factory() as session:
            if not list_only:
                created = compute_reliability_snapshots(
                    session, club_id=club_id, rules=bundle.reliability
                )
                session.commit()
            rows = latest_reliability(session, club_id=club_id, window_days=days)
    except ConfigLoadError as exc:
        typer.secho(f"配置无效: {exc}", fg=typer.colors.RED, err=True)
        raise typer.Exit(code=2) from exc
    except Exception as exc:
        typer.secho(f"可靠度计算失败: {exc}", fg=typer.colors.RED, err=True)
        raise typer.Exit(code=2) from exc
    if not list_only:
        typer.secho(f"[OK] 已生成 {created} 条可靠度快照", fg=typer.colors.GREEN)
    if not rows:
        typer.echo("暂无可靠度数据(需先有转会 Claim Outcome)")
        return
    for row in rows:
        est = (
            f"{row.estimate:.2%} [{row.interval_low:.0%}-{row.interval_high:.0%}]"
            if row.estimate is not None
            else "-"
        )
        typer.echo(
            f"  {row.subject_type:<6} {row.subject_id:<24} topic={row.topic:<10} "
            f"claim={row.claim_type:<12} n={row.effective_samples}/{row.sample_size} "
            f"level={row.level:<12} est={est}"
        )


@app.command("health")
def health_cmd(
    club: Annotated[
        str | None, typer.Option("--club", help="俱乐部 ID, 默认取配置 default_club。")
    ] = None,
    list_only: Annotated[bool, typer.Option("--list", help="只列出最新健康度。")] = False,
    window_hours: Annotated[int, typer.Option("--window-hours", min=1, max=720)] = 24,
    config_dir: Annotated[str | None, typer.Option("--config-dir", help="配置文件目录。")] = None,
) -> None:
    """Phase 15: 计算/查看信源抓取健康度(与内容可靠度分离)。"""
    try:
        bundle = load_config(_resolve_config_dir(config_dir))
        club_id = _require_club(club, bundle)
        database_url = database_url_from_config(bundle.app)
        upgrade_to_head(database_url)
        session_factory = create_session_factory(create_engine(database_url))
        with session_factory() as session:
            if not list_only:
                created = snapshot_source_health(
                    session, club_id=club_id, window_hours=window_hours
                )
                session.commit()
            rows = latest_health(session, club_id=club_id)
    except ConfigLoadError as exc:
        typer.secho(f"配置无效: {exc}", fg=typer.colors.RED, err=True)
        raise typer.Exit(code=2) from exc
    except Exception as exc:
        typer.secho(f"健康度计算失败: {exc}", fg=typer.colors.RED, err=True)
        raise typer.Exit(code=2) from exc
    if not list_only:
        typer.secho(f"[OK] 已生成 {created} 条健康度快照", fg=typer.colors.GREEN)
    for row in rows:
        latency = f"{row.avg_latency_ms:.0f}ms" if row.avg_latency_ms is not None else "-"
        typer.echo(
            f"  {row.source_id:<22} status={row.status:<10} ok={row.success_count} "
            f"fail={row.fail_count} latency={latency} fresh={row.freshness_hours} h"
        )


@match_app.command("add-fixture")
def match_add_fixture_cmd(
    competition: Annotated[str, typer.Option("--competition", help="赛事名称。")],
    home: Annotated[str, typer.Option("--home", help="主队。")],
    away: Annotated[str, typer.Option("--away", help="客队。")],
    kickoff: Annotated[
        str, typer.Option("--kickoff", help="开球时间 ISO 或 YYYY-MM-DD HH:MM(视为 UTC)。")
    ],
    status: Annotated[
        str, typer.Option("--status", help="scheduled|live|finished|postponed|cancelled。")
    ] = "scheduled",
    home_score: Annotated[int | None, typer.Option("--home-score")] = None,
    away_score: Annotated[int | None, typer.Option("--away-score")] = None,
    round_label: Annotated[str | None, typer.Option("--round")] = None,
    external_id: Annotated[str | None, typer.Option("--external-id")] = None,
    source_url: Annotated[str | None, typer.Option("--source-url")] = None,
    club: Annotated[
        str | None, typer.Option("--club", help="俱乐部 ID, 默认取配置 default_club。")
    ] = None,
    config_dir: Annotated[str | None, typer.Option("--config-dir", help="配置文件目录。")] = None,
) -> None:
    """幂等录入一场比赛(同一对阵+开球时间只更新不重复)。"""
    try:
        bundle = load_config(_resolve_config_dir(config_dir))
        club_id = _require_club(club, bundle)
        database_url = database_url_from_config(bundle.app)
        upgrade_to_head(database_url)
        session_factory = create_session_factory(create_engine(database_url))
        with session_factory() as session:
            fixture = upsert_fixture(
                session,
                club_id=club_id,
                competition=competition,
                home_club=home,
                away_club=away,
                kickoff_at=_parse_kickoff(kickoff),
                status=status,
                home_score=home_score,
                away_score=away_score,
                round_label=round_label,
                external_id=external_id,
                source_url=source_url,
            )
            session.commit()
    except ConfigLoadError as exc:
        typer.secho(f"配置无效: {exc}", fg=typer.colors.RED, err=True)
        raise typer.Exit(code=2) from exc
    typer.secho(f"[OK] 赛程已记录: {fixture.id} ({home} vs {away})", fg=typer.colors.GREEN)


@match_app.command("add-lineup")
def match_add_lineup_cmd(
    fixture: Annotated[str, typer.Option("--fixture", help="Fixture ID。")],
    club_side: Annotated[str, typer.Option("--club-side", help="home|away。")],
    player: Annotated[
        list[str], typer.Option("--player", help="Name|POS|number|starter/bench, 可重复。")
    ],
    source_url: Annotated[str | None, typer.Option("--source-url")] = None,
    config_dir: Annotated[str | None, typer.Option("--config-dir", help="配置文件目录。")] = None,
) -> None:
    """录入一队名单。"""
    try:
        bundle = load_config(_resolve_config_dir(config_dir))
        database_url = database_url_from_config(bundle.app)
        upgrade_to_head(database_url)
        session_factory = create_session_factory(create_engine(database_url))
        players = []
        for entry in player:
            parts = [part.strip() for part in entry.split("|")]
            players.append(
                {
                    "player_name": parts[0],
                    "position": parts[1] if len(parts) > 1 and parts[1] else None,
                    "shirt_number": int(parts[2]) if len(parts) > 2 and parts[2] else None,
                    "is_starting": (parts[3] if len(parts) > 3 else "starter") != "bench",
                }
            )
        with session_factory() as session:
            created = add_lineup_rows(
                session,
                fixture_id=fixture,
                club=club_side,
                players=players,
                source_url=source_url,
            )
            session.commit()
    except ConfigLoadError as exc:
        typer.secho(f"配置无效: {exc}", fg=typer.colors.RED, err=True)
        raise typer.Exit(code=2) from exc
    typer.secho(f"[OK] 名单已录入: {created} 名球员", fg=typer.colors.GREEN)


@match_app.command("add-callup")
def match_add_callup_cmd(
    player: Annotated[str, typer.Option("--player")],
    team: Annotated[str, typer.Option("--team", help="国家队名称。")],
    valid_from: Annotated[str, typer.Option("--from", help="生效日期 YYYY-MM-DD。")],
    status: Annotated[
        str, typer.Option("--status", help="called_up|withdrawn|returned|injured。")
    ] = "called_up",
    competition: Annotated[str | None, typer.Option("--competition")] = None,
    valid_to: Annotated[str | None, typer.Option("--to")] = None,
    source_url: Annotated[str | None, typer.Option("--source-url")] = None,
    club: Annotated[
        str | None, typer.Option("--club", help="俱乐部 ID, 默认取配置 default_club。")
    ] = None,
    config_dir: Annotated[str | None, typer.Option("--config-dir", help="配置文件目录。")] = None,
) -> None:
    """录入国脚征召/退队/回归。"""
    try:
        bundle = load_config(_resolve_config_dir(config_dir))
        club_id = _require_club(club, bundle)
        database_url = database_url_from_config(bundle.app)
        upgrade_to_head(database_url)
        session_factory = create_session_factory(create_engine(database_url))
        with session_factory() as session:
            row = add_callup(
                session,
                club_id=club_id,
                player_name=player,
                national_team=team,
                valid_from=_parse_date(valid_from),
                status=status,
                competition=competition,
                valid_to=_parse_date(valid_to) if valid_to else None,
                source_url=source_url,
            )
            session.commit()
    except ConfigLoadError as exc:
        typer.secho(f"配置无效: {exc}", fg=typer.colors.RED, err=True)
        raise typer.Exit(code=2) from exc
    typer.secho(f"[OK] 征召记录: {row.id}", fg=typer.colors.GREEN)


@match_app.command("add-squad")
def match_add_squad_cmd(
    player: Annotated[str, typer.Option("--player")],
    valid_from: Annotated[str, typer.Option("--from", help="生效日期 YYYY-MM-DD。")],
    scope: Annotated[
        str,
        typer.Option(
            "--scope", help="first_team|reserve|primavera|academy|women|legends|club_wide。"
        ),
    ] = "first_team",
    valid_to: Annotated[str | None, typer.Option("--to")] = None,
    club: Annotated[
        str | None, typer.Option("--club", help="俱乐部 ID, 默认取配置 default_club。")
    ] = None,
    config_dir: Annotated[str | None, typer.Option("--config-dir", help="配置文件目录。")] = None,
) -> None:
    """录入球员-俱乐部归属(国脚模块成员过滤用)。"""
    try:
        bundle = load_config(_resolve_config_dir(config_dir))
        club_id = _require_club(club, bundle)
        database_url = database_url_from_config(bundle.app)
        upgrade_to_head(database_url)
        session_factory = create_session_factory(create_engine(database_url))
        with session_factory() as session:
            row = add_squad_membership(
                session,
                club_id=club_id,
                player_name=player,
                valid_from=_parse_date(valid_from),
                team_scope=scope,
                valid_to=_parse_date(valid_to) if valid_to else None,
            )
            session.commit()
    except ConfigLoadError as exc:
        typer.secho(f"配置无效: {exc}", fg=typer.colors.RED, err=True)
        raise typer.Exit(code=2) from exc
    typer.secho(f"[OK] 归属记录: {row.id}", fg=typer.colors.GREEN)


@match_app.command("list")
def match_list_cmd(
    club: Annotated[
        str | None, typer.Option("--club", help="俱乐部 ID, 默认取配置 default_club。")
    ] = None,
    config_dir: Annotated[str | None, typer.Option("--config-dir", help="配置文件目录。")] = None,
) -> None:
    """列出赛程与有效征召。"""
    try:
        bundle = load_config(_resolve_config_dir(config_dir))
        club_id = _require_club(club, bundle)
        database_url = database_url_from_config(bundle.app)
        upgrade_to_head(database_url)
        session_factory = create_session_factory(create_engine(database_url))
        with session_factory() as session:
            fixtures = list(
                session.scalars(
                    select(FixtureRecord)
                    .where(FixtureRecord.club_id == club_id)
                    .order_by(FixtureRecord.kickoff_at)
                )
            )
            callups = list(
                session.scalars(
                    select(NationalTeamCallupRecord)
                    .where(NationalTeamCallupRecord.club_id == club_id)
                    .order_by(NationalTeamCallupRecord.valid_from.desc())
                )
            )
    except ConfigLoadError as exc:
        typer.secho(f"配置无效: {exc}", fg=typer.colors.RED, err=True)
        raise typer.Exit(code=2) from exc
    typer.echo("赛程:")
    for fixture in fixtures:
        score = (
            f"{fixture.home_score}-{fixture.away_score}" if fixture.home_score is not None else "-"
        )
        typer.echo(
            f"  {fixture.kickoff_at.date()} {fixture.competition:<16} "
            f"{fixture.home_club} vs {fixture.away_club} [{fixture.status}] {score}"
        )
    typer.echo("有效征召:")
    for callup in callups:
        typer.echo(
            f"  {callup.player_name} -> {callup.national_team} "
            f"[{callup.status}] {callup.valid_from.date()}"
        )


def _parse_kickoff(value: str) -> datetime:
    """解析开球时间; 无时区时视为 UTC。"""
    parsed = datetime.fromisoformat(value.replace(" ", "T"))
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=UTC)
    return parsed


def _parse_date(value: str) -> datetime:
    from datetime import date as _date

    return datetime.combine(_date.fromisoformat(value), datetime.min.time(), tzinfo=UTC)


@experiment_app.command("run")
def experiment_run_cmd(
    override: Annotated[
        str,
        typer.Option(
            "--override", help="key=value 列表, 逗号分隔, 如 ranking.weights.base_importance=0.30"
        ),
    ],
    club: Annotated[
        str | None, typer.Option("--club", help="俱乐部 ID, 默认取配置 default_club。")
    ] = None,
    report_date: Annotated[
        str | None, typer.Option("--date", help="业务日期 YYYY-MM-DD, 默认今天。")
    ] = None,
    outputs_dir: Annotated[str | None, typer.Option("--outputs-dir", help="输出目录。")] = None,
    config_dir: Annotated[str | None, typer.Option("--config-dir", help="配置文件目录。")] = None,
) -> None:
    """同一输入快照跑 base/variant 两套权重 Edition, 供人工满意度对比。"""
    try:
        bundle = load_config(_resolve_config_dir(config_dir))
        club_id = _require_club(club, bundle)
        date_value = (
            report_date or datetime.now(ZoneInfo(bundle.app.job.timezone)).date().isoformat()
        )
        outputs_root = Path(outputs_dir or bundle.app.paths.outputs)
        spec = parse_override_spec(override)
        database_url = database_url_from_config(bundle.app)
        upgrade_to_head(database_url)
        session_factory = create_session_factory(create_engine(database_url))
        with session_factory() as session:
            result = run_experiment(
                session,
                bundle=bundle,
                club_id=club_id,
                business_date=date_value,
                outputs_root=outputs_root,
                override_spec=spec,
                authority_source_ids=_authority_sources(bundle),
            )
            session.commit()
            report_path = write_comparison_report(
                session,
                experiment_id=result.experiment_id,
                outputs_root=outputs_root,
            )
    except ConfigLoadError as exc:
        typer.secho(f"配置无效: {exc}", fg=typer.colors.RED, err=True)
        raise typer.Exit(code=2) from exc
    except ValueError as exc:
        typer.secho(str(exc), fg=typer.colors.RED, err=True)
        raise typer.Exit(code=2) from exc
    typer.secho(f"[OK] 实验已创建: {result.experiment_id}", fg=typer.colors.GREEN)
    typer.echo(f"  base   Edition: {result.base_edition_id}")
    typer.echo(f"  variant Edition: {result.variant_edition_id}")
    for key, value in spec.items():
        typer.echo(f"  override: {key} = {value}")
    typer.echo(f"  对比报告: {report_path}")


@experiment_app.command("list")
def experiment_list_cmd(
    club: Annotated[
        str | None, typer.Option("--club", help="俱乐部 ID, 默认取配置 default_club。")
    ] = None,
    config_dir: Annotated[str | None, typer.Option("--config-dir", help="配置文件目录。")] = None,
) -> None:
    """列出 A/B 实验与裁决状态。"""
    try:
        bundle = load_config(_resolve_config_dir(config_dir))
        club_id = _require_club(club, bundle)
        database_url = database_url_from_config(bundle.app)
        upgrade_to_head(database_url)
        session_factory = create_session_factory(create_engine(database_url))
        with session_factory() as session:
            rows = list_experiments(session, club_id=club_id)
    except ConfigLoadError as exc:
        typer.secho(f"配置无效: {exc}", fg=typer.colors.RED, err=True)
        raise typer.Exit(code=2) from exc
    if not rows:
        typer.echo("暂无实验")
        return
    for row in rows:
        winner = row.winner or "-"
        typer.echo(
            f"  {row.id[:8]} {row.business_date} status={row.status:<8} "
            f"winner={winner:<7} base={row.base_edition_id[:8]} "
            f"variant={row.variant_edition_id[:8]} spec={row.override_spec}"
        )


@experiment_app.command("decide")
def experiment_decide_cmd(
    experiment: Annotated[str, typer.Option("--experiment", help="实验 ID。")],
    winner: Annotated[str, typer.Option("--winner", help="base|variant。")],
    operator: Annotated[str, typer.Option("--operator", help="裁决人标识。")],
    reason: Annotated[str | None, typer.Option("--reason", help="裁决理由。")] = None,
    write_back: Annotated[
        bool, typer.Option("--write-back", help="把胜者权重写回 config/ranking.yaml(带备份)。")
    ] = False,
    config_dir: Annotated[str | None, typer.Option("--config-dir", help="配置文件目录。")] = None,
) -> None:
    """裁决实验; --write-back 将胜者权重写回 ranking.yaml(原文件备份 .bak-<id>)。"""
    try:
        bundle = load_config(_resolve_config_dir(config_dir))
        config_root = Path(_resolve_config_dir(config_dir))
        database_url = database_url_from_config(bundle.app)
        upgrade_to_head(database_url)
        session_factory = create_session_factory(create_engine(database_url))
        with session_factory() as session:
            row = decide_experiment(
                session,
                experiment_id=experiment,
                winner=winner,
                operator=operator,
                reason=reason,
                ranking_path=config_root / "ranking.yaml" if write_back else None,
                write_back=write_back,
            )
            session.commit()
    except ConfigLoadError as exc:
        typer.secho(f"配置无效: {exc}", fg=typer.colors.RED, err=True)
        raise typer.Exit(code=2) from exc
    except ValueError as exc:
        typer.secho(str(exc), fg=typer.colors.RED, err=True)
        raise typer.Exit(code=2) from exc
    typer.secho(f"[OK] 实验已裁决: winner={row.winner}", fg=typer.colors.GREEN)
    if write_back:
        typer.echo("  已写回 config/ranking.yaml (原文件备份为 .bak 文件, 请人工 review 后提交)")


@experiment_app.command("report")
def experiment_report_cmd(
    experiment: Annotated[str, typer.Option("--experiment", help="实验 ID。")],
    outputs_dir: Annotated[str | None, typer.Option("--outputs-dir", help="输出目录。")] = None,
    config_dir: Annotated[str | None, typer.Option("--config-dir", help="配置文件目录。")] = None,
) -> None:
    """重新生成/查看 A/B 实验对比报告。"""
    try:
        bundle = load_config(_resolve_config_dir(config_dir))
        outputs_root = Path(outputs_dir or bundle.app.paths.outputs)
        database_url = database_url_from_config(bundle.app)
        upgrade_to_head(database_url)
        session_factory = create_session_factory(create_engine(database_url))
        with session_factory() as session:
            path = write_comparison_report(
                session, experiment_id=experiment, outputs_root=outputs_root
            )
    except ConfigLoadError as exc:
        typer.secho(f"配置无效: {exc}", fg=typer.colors.RED, err=True)
        raise typer.Exit(code=2) from exc
    except ValueError as exc:
        typer.secho(str(exc), fg=typer.colors.RED, err=True)
        raise typer.Exit(code=2) from exc
    typer.secho(f"[OK] 对比报告: {path}", fg=typer.colors.GREEN)


wechat_app = typer.Typer(help="微信公众号草稿箱对接。")
app.add_typer(wechat_app, name="wechat")


def _wechat_outputs_root(bundle: ConfigBundle, outputs_dir: str | None) -> Path:
    return Path(outputs_dir or bundle.app.paths.outputs)


def _wechat_config_root(config_dir: str | None) -> Path:
    return _resolve_config_dir(config_dir)


@wechat_app.command("preview")
def wechat_preview_cmd(
    edition_id: Annotated[str, typer.Argument(help="Edition ID。")],
    issue_no: Annotated[
        str | None,
        typer.Option("--issue-no", help="刊号, 默认读取 wechat.yaml。"),
    ] = None,
    outputs_dir: Annotated[str | None, typer.Option("--outputs-dir", help="输出目录。")] = None,
    config_dir: Annotated[str | None, typer.Option("--config-dir", help="配置文件目录。")] = None,
) -> None:
    """渲染 Edition 为公众号 HTML, 只写本地文件, 不请求微信。"""
    try:
        bundle = load_config(_wechat_config_root(config_dir))
        database_url = database_url_from_config(bundle.app)
        upgrade_to_head(database_url)
        session_factory = create_session_factory(create_engine(database_url))
        with session_factory() as session:
            result = push_edition_draft(
                session,
                edition_id=edition_id,
                config=bundle.wechat,
                config_root=_wechat_config_root(config_dir),
                outputs_root=_wechat_outputs_root(bundle, outputs_dir),
                issue_no=issue_no,
                preview=True,
            )
    except ConfigLoadError as exc:
        typer.secho(f"配置无效: {exc}", fg=typer.colors.RED, err=True)
        raise typer.Exit(code=2) from exc
    except Exception as exc:
        typer.secho(f"wechat preview 失败: {exc}", fg=typer.colors.RED, err=True)
        raise typer.Exit(code=2) from exc
    typer.secho(f"[OK] 公众号 HTML 预览已生成: {result['preview_path']}", fg=typer.colors.GREEN)
    typer.echo(f"  微信安全版(复制粘贴用): {result.get('preview_safe_path', '(无)')}")
    typer.echo(f"  标题: {result['title']}")
    typer.echo(f"  内容 hash: {result['content_hash']}")


@wechat_app.command("review")
def wechat_review_cmd(
    edition_id: Annotated[str, typer.Argument(help="Edition ID。")],
    issue_no: Annotated[str | None, typer.Option("--issue-no")] = None,
    cover_image_url: Annotated[str | None, typer.Option("--cover-image-url")] = None,
    config_dir: Annotated[str | None, typer.Option("--config-dir")] = None,
) -> None:
    """对公众号定稿运行审稿模型并保存结果。"""
    try:
        root = _wechat_config_root(config_dir)
        bundle = load_config(root)
        database_url = database_url_from_config(bundle.app)
        upgrade_to_head(database_url)
        session_factory = create_session_factory(create_engine(database_url))
        with session_factory() as session:
            result = push_edition_draft(
                session,
                edition_id=edition_id,
                config=bundle.wechat,
                config_root=root,
                outputs_root=_wechat_outputs_root(bundle, None),
                issue_no=issue_no,
                cover_image_url=cover_image_url,
                review_bundle=bundle,
                review_only=True,
            )
            session.commit()
    except Exception as exc:
        typer.secho(f"wechat review 失败: {exc}", fg=typer.colors.RED, err=True)
        raise typer.Exit(code=2) from exc
    typer.echo(json.dumps(result, ensure_ascii=False, indent=2))
    if result["status"] in ("blocked", "failed"):
        raise typer.Exit(code=2)


@wechat_app.command("push")
def wechat_push_cmd(
    edition_id: Annotated[str, typer.Argument(help="Edition ID。")],
    issue_no: Annotated[
        str | None,
        typer.Option("--issue-no", help="刊号, 默认读取 wechat.yaml。"),
    ] = None,
    cover_image_url: Annotated[
        str | None, typer.Option("--cover-image-url", help="封面图片 URL, 默认取首篇配图。")
    ] = None,
    outputs_dir: Annotated[str | None, typer.Option("--outputs-dir", help="输出目录。")] = None,
    config_dir: Annotated[str | None, typer.Option("--config-dir", help="配置文件目录。")] = None,
) -> None:
    """渲染 Edition 并推送到微信公众号草稿箱。"""
    try:
        bundle = load_config(_wechat_config_root(config_dir))
        database_url = database_url_from_config(bundle.app)
        upgrade_to_head(database_url)
        session_factory = create_session_factory(create_engine(database_url))
        with session_factory() as session:
            try:
                result = push_edition_draft(
                    session,
                    edition_id=edition_id,
                    config=bundle.wechat,
                    config_root=_wechat_config_root(config_dir),
                    outputs_root=_wechat_outputs_root(bundle, outputs_dir),
                    issue_no=issue_no,
                    cover_image_url=cover_image_url,
                    preview=False,
                    review_bundle=bundle,
                )
            except Exception:
                # 失败审计(publication_records.status=failed)必须在回滚前落库
                with contextlib.suppress(Exception):
                    session.commit()
                raise
            session.commit()
    except ConfigLoadError as exc:
        typer.secho(f"配置无效: {exc}", fg=typer.colors.RED, err=True)
        raise typer.Exit(code=2) from exc
    except Exception as exc:
        typer.secho(f"wechat push 失败: {exc}", fg=typer.colors.RED, err=True)
        raise typer.Exit(code=2) from exc
    typer.secho(f"[OK] 已推送草稿 media_id={result['draft_media_id']}", fg=typer.colors.GREEN)
    typer.echo(f"  标题: {result['title']}")
    typer.echo(f"  本地预览: {result['preview_path']}")


@wechat_app.command("publish")
def wechat_publish_cmd(
    edition_id: Annotated[str, typer.Argument(help="Edition ID, 必须已推送草稿。")],
    config_dir: Annotated[str | None, typer.Option("--config-dir", help="配置文件目录。")] = None,
) -> None:
    """把已推送的公众号草稿提交正式发布(不可撤回, 需 publish_mode: manual)。"""
    try:
        bundle = load_config(_wechat_config_root(config_dir))
        database_url = database_url_from_config(bundle.app)
        upgrade_to_head(database_url)
        session_factory = create_session_factory(create_engine(database_url))
        with session_factory() as session:
            try:
                result = publish_edition_draft(
                    session,
                    edition_id=edition_id,
                    config=bundle.wechat,
                )
            except Exception:
                # 失败审计(publication_records.status=publish_failed)必须在回滚前落库
                with contextlib.suppress(Exception):
                    session.commit()
                raise
            session.commit()
    except ConfigLoadError as exc:
        typer.secho(f"配置无效: {exc}", fg=typer.colors.RED, err=True)
        raise typer.Exit(code=2) from exc
    except Exception as exc:
        typer.secho(f"wechat publish 失败: {exc}", fg=typer.colors.RED, err=True)
        raise typer.Exit(code=2) from exc
    status = str(result["status"])
    color = typer.colors.GREEN if status == "published" else typer.colors.YELLOW
    typer.secho(f"[{status.upper()}] publish_id={result['publish_id']}", fg=color)
    if result.get("article_url"):
        typer.echo(f"  文章链接: {result['article_url']}")
    if result.get("warning"):
        typer.secho(f"  警告: {result['warning']}", fg=typer.colors.YELLOW)


@wechat_app.command("list")
def wechat_list_cmd(
    offset: Annotated[int, typer.Option("--offset", min=0, help="分页偏移。")] = 0,
    count: Annotated[int, typer.Option("--count", min=1, max=20, help="每页数量。")] = 20,
    config_dir: Annotated[str | None, typer.Option("--config-dir", help="配置文件目录。")] = None,
) -> None:
    """列出微信公众号草稿箱。"""
    try:
        bundle = load_config(_wechat_config_root(config_dir))
        client = WechatClient(bundle.wechat)
        with client:
            data = client.list_drafts(offset=offset, count=count)
    except ConfigLoadError as exc:
        typer.secho(f"配置无效: {exc}", fg=typer.colors.RED, err=True)
        raise typer.Exit(code=2) from exc
    except WechatApiError as exc:
        typer.secho(f"微信 API 错误: {exc}", fg=typer.colors.RED, err=True)
        raise typer.Exit(code=2) from exc
    typer.echo(f"total_count={data.get('total_count')} item_count={len(data.get('item') or [])}")
    for item in data.get("item") or []:
        typer.echo(f"  {item.get('media_id')} {item.get('update_time')}")


@wechat_app.command("get")
def wechat_get_cmd(
    media_id: Annotated[str, typer.Argument(help="草稿 media_id。")],
    config_dir: Annotated[str | None, typer.Option("--config-dir", help="配置文件目录。")] = None,
) -> None:
    """查看草稿箱中指定草稿。"""
    try:
        bundle = load_config(_wechat_config_root(config_dir))
        client = WechatClient(bundle.wechat)
        with client:
            data = client.get_draft(media_id)
    except ConfigLoadError as exc:
        typer.secho(f"配置无效: {exc}", fg=typer.colors.RED, err=True)
        raise typer.Exit(code=2) from exc
    except WechatApiError as exc:
        typer.secho(f"微信 API 错误: {exc}", fg=typer.colors.RED, err=True)
        raise typer.Exit(code=2) from exc
    typer.echo(json.dumps(data, ensure_ascii=False, indent=2))


@wechat_app.command("delete")
def wechat_delete_cmd(
    media_id: Annotated[str, typer.Argument(help="草稿 media_id。")],
    config_dir: Annotated[str | None, typer.Option("--config-dir", help="配置文件目录。")] = None,
) -> None:
    """删除草稿箱中指定草稿。"""
    try:
        bundle = load_config(_wechat_config_root(config_dir))
        database_url = database_url_from_config(bundle.app)
        upgrade_to_head(database_url)
        session_factory = create_session_factory(create_engine(database_url))
        with session_factory() as session:
            delete_edition_draft(session, media_id=media_id, config=bundle.wechat)
    except ConfigLoadError as exc:
        typer.secho(f"配置无效: {exc}", fg=typer.colors.RED, err=True)
        raise typer.Exit(code=2) from exc
    except WechatApiError as exc:
        typer.secho(f"微信 API 错误: {exc}", fg=typer.colors.RED, err=True)
        raise typer.Exit(code=2) from exc
    typer.secho(f"[OK] 已删除草稿 {media_id}", fg=typer.colors.GREEN)


def _authority_sources(bundle: ConfigBundle) -> set[str]:
    """从配置提取 authority 角色信源, 供评分与 compose 判断官方来源。"""
    return {source.id for source in bundle.sources if "authority" in source.roles}


def _print_collect_summary(summary: CollectSummary) -> None:
    status = summary.status.value
    color = (
        typer.colors.GREEN
        if summary.status == JobStatus.SUCCESS
        else typer.colors.YELLOW
        if summary.status == JobStatus.PARTIAL_SUCCESS
        else typer.colors.RED
    )
    typer.secho(f"[{status.upper()}] 俱乐部 {summary.club_id} 采集完成", fg=color)
    typer.echo(f"  Job: {summary.job_run_id}")
    typer.echo(f"  新增文章: {summary.total_items}")
    for outcome in summary.sources:
        state = "ok " if outcome.ok else "ERR"
        detail = f"{outcome.item_count} 条 (新增 {outcome.inserted})"
        if outcome.error_message:
            detail = f"失败: {outcome.error_message}"
        typer.echo(f"  {state} {outcome.source_id:<22} {detail}")
