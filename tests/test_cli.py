"""CLI command tests for config, database and source management."""

from __future__ import annotations

from pathlib import Path

from typer.testing import CliRunner

from club_news import __version__
from club_news.cli import app

runner = CliRunner()


def test_help_exits_zero() -> None:
    result = runner.invoke(app, ["--help"])

    assert result.exit_code == 0
    assert "Usage" in result.stdout


def test_version_flag() -> None:
    result = runner.invoke(app, ["--version"])

    assert result.exit_code == 0
    assert result.stdout.strip() == __version__


def test_config_validate_repo_config(repo_config_dir: Path) -> None:
    result = runner.invoke(app, ["config", "validate", "--config-dir", str(repo_config_dir)])

    assert result.exit_code == 0
    assert "配置有效" in result.stdout


def test_config_validate_rejects_invalid_config(tmp_config_dir: Path) -> None:
    path = tmp_config_dir / "clubs.yaml"
    path.write_text(
        path.read_text(encoding="utf-8").replace("schema_version: 1", "schema_version: 2"),
        encoding="utf-8",
    )

    result = runner.invoke(app, ["config", "validate", "--config-dir", str(tmp_config_dir)])

    assert result.exit_code == 2
    assert "配置无效" in result.stderr


def test_config_show_redacts_secrets(tmp_config_dir: Path) -> None:
    result = runner.invoke(app, ["config", "show", "--config-dir", str(tmp_config_dir)])

    assert result.exit_code == 0
    assert "secret-value" not in result.stdout
    assert "***" in result.stdout


def test_db_upgrade_and_status(tmp_config_dir: Path) -> None:
    upgrade = runner.invoke(app, ["db", "upgrade", "--config-dir", str(tmp_config_dir)])

    assert upgrade.exit_code == 0
    assert "已升级" in upgrade.stdout

    status = runner.invoke(app, ["db", "status", "--config-dir", str(tmp_config_dir)])

    assert status.exit_code == 0
    assert "0002" in status.stdout


def test_db_status_reports_unmigrated(tmp_config_dir: Path) -> None:
    result = runner.invoke(app, ["db", "status", "--config-dir", str(tmp_config_dir)])

    assert result.exit_code == 0
    assert "(未迁移)" in result.stdout


def test_source_list_shows_enabled_markers(repo_config_dir: Path) -> None:
    result = runner.invoke(app, ["source", "list", "--config-dir", str(repo_config_dir)])

    assert result.exit_code == 0
    assert "inter_official_news" in result.stdout
    assert "fcinternews" in result.stdout
    assert "on " in result.stdout
    assert "off" in result.stdout


def test_source_test_unknown_id(tmp_config_dir: Path) -> None:
    result = runner.invoke(
        app, ["source", "test", "does_not_exist", "--config-dir", str(tmp_config_dir)]
    )

    assert result.exit_code == 2
    assert "信源不存在" in result.stderr
