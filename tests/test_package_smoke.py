from typer.testing import CliRunner

from club_news import __version__
from club_news.cli import app


def test_version_flag() -> None:
    result = CliRunner().invoke(app, ["--version"])

    assert result.exit_code == 0
    assert result.stdout.strip() == __version__


def test_no_args_shows_help() -> None:
    result = CliRunner().invoke(app)

    assert result.exit_code == 0
    assert "Usage" in result.stdout
