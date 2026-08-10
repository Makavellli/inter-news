"""Command-line interface for the inter-news project."""

from __future__ import annotations

import os
from pathlib import Path
from typing import Annotated

import typer

from club_news import __version__
from club_news.config.loader import ConfigLoadError, load_config
from club_news.config.redaction import redact_yaml
from club_news.logging_setup import configure_logging
from club_news.storage.db import database_url_from_config
from club_news.storage.migrations import current_revision, upgrade_to_head

app = typer.Typer(
    name="club-news",
    help="俱乐部新闻生产系统 (Phase 1: 配置与数据库基础)。",
    invoke_without_command=True,
    no_args_is_help=False,
)

config_app = typer.Typer(help="配置校验与查看。")
db_app = typer.Typer(help="SQLite 数据库迁移与状态。")
app.add_typer(config_app, name="config")
app.add_typer(db_app, name="db")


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
    configure_logging()
    if ctx.invoked_subcommand is None:
        typer.echo(ctx.get_help())


def _resolve_config_dir(value: str | None) -> Path:
    return Path(value) if value else Path(os.getenv("CLUB_NEWS_CONFIG_DIR", "config"))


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
