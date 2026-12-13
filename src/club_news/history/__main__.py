"""Local operator entry point. Never connects to the publication pipeline."""

import json
import os
from pathlib import Path
from typing import Annotated, Literal

import typer
from dotenv import load_dotenv

from .base import Data, Studio, locked, now, read
from .sources import allowed
from .tasks import action, create, execute, folder, refresh
from .topics import Topic, add, discover, merge

app = typer.Typer(no_args_is_help=True, pretty_exceptions_show_locals=False)


def studio() -> Studio:
    load_dotenv(Path(".env"))
    return Studio(Path(os.getenv("CLUB_NEWS_CONFIG_DIR", "config")))


def show(x: object) -> None:
    typer.echo(json.dumps(x, ensure_ascii=False, indent=2))


@app.command("add")
def manual(
    title: str,
    category: str,
    url: Annotated[list[str] | None, typer.Option()] = None,
    angle: str = "",
) -> None:
    s = studio()
    with locked(s.root):
        refresh(s)
        show(add(s, Topic(title=title, category=category, urls=url or [], angle=angle)))


@app.command("discover")
def scan(query: str = "") -> None:
    s = studio()
    with locked(s.root):
        refresh(s)
        show(discover(s, query))


@app.command("list")
def listing(status: str = "", category: str = "", query: str = "", minimum: int = 0) -> None:
    s = studio()
    for t in sorted(s.index["topics"].values(), key=lambda t: -t["score"]):
        if (
            (status and status != t["status"])
            or (category and category != t["category"])
            or query not in t["title"]
            or t["score"] < minimum
        ):
            continue
        show(
            {k: t[k] for k in ("topicId", "title", "status", "category", "score")}
            | {"recommended": t["score"] >= s.cfg["recommend"] and t["status"] == "READY"}
        )


@app.command("tasks")
def tasks(status: str = "") -> None:
    """Find existing jobs, including failures and pending reviews."""
    s = studio()
    for t in s.index["tasks"].values():
        if not status or t["status"] == status:
            show({k: t[k] for k in ("taskId", "topicId", "revision", "status")})


@app.command("seeds")
def seeds() -> None:
    """Evaluate the configured seed list, leaving publication history untouched."""
    s = studio()
    with locked(s.root):
        refresh(s)
        for category, title in s.cfg["seeds"]:
            show(add(s, Topic(title=title, category=category)))


@app.command("show")
def details(key: str) -> None:
    s = studio()
    if key in s.index["tasks"]:
        task = s.index["tasks"][key]
        show(dict(**task, folder=str(folder(s, task).resolve())))
    else:
        show(s.index["topics"][key])


@app.command()
def edit(topic: str, actor: str, patch: Path) -> None:
    """Provide a partial Topic JSON, optionally score, status or mergeInto."""
    s = studio()
    with locked(s.root):
        refresh(s)
        old = s.index["topics"][topic]
        if old["status"] in {"MERGED", "PUBLISHED", "IN_PROGRESS"} or not actor.strip():
            raise ValueError("topic is locked")
        value: Data = read(patch)
        s.index["events"].append(
            dict(topic=topic, before=old.copy(), actor=actor, at=now(), patch=value.copy())
        )
        if "mergeInto" in value:
            target = s.index["topics"][value["mergeInto"]]
            if target == old or target["status"] == "MERGED":
                raise ValueError("invalid target")
            merge(s, target, old)
            old.update(status="MERGED", mergedIntoTopicId=target["topicId"])
        else:
            score = value.pop("score", old["score"])
            status = value.pop("status", old["status"])
            updated = Topic.model_validate({k: old[k] for k in Topic.model_fields} | value)
            for u in updated.urls:
                allowed(u, s.cfg)
            if (
                status not in {"READY", "CANDIDATE", "DISABLED"}
                or not 0 <= score <= 100
                or updated.category not in s.cfg["categories"]
            ):
                raise ValueError("invalid topic")
            old.update(updated.model_dump(), status=status, score=score)
        s.save()
        show(old)


@app.command()
def start(
    topic: str, url: Annotated[list[str] | None, typer.Option()] = None, brief: str = ""
) -> None:
    show(create(studio(), topic, url or [], brief))


@app.command()
def run(task: str, proof_only: bool = False) -> None:
    """Use --proof-only on an edited manuscript to typeset locally without model calls."""
    s = studio()
    execute(s, task, proof_only=proof_only)
    show(s.index["tasks"][task])


@app.command()
def review(
    task: str,
    revision: int,
    actor: str,
    operation: Literal["approve", "cancel", "revise", "rerender", "publish-confirm"],
    patch: Path | None = None,
) -> None:
    s = studio()
    action(s, task, revision, actor, operation, read(patch) if patch else {})
    show(s.index["tasks"][task])


if __name__ == "__main__":
    app()
