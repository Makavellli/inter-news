"""Minimal command-line shell for the initialized project."""

from typing import Annotated

import typer

from club_news import __version__

app = typer.Typer(
    name="club-news",
    help="俱乐部新闻生产系统 (当前仅提供项目骨架)。",
    invoke_without_command=True,
    no_args_is_help=False,
)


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
    """Initialize the CLI surface without implementing business commands."""
    if ctx.invoked_subcommand is None:
        typer.echo(ctx.get_help())
