"""每日日报构建: 选择已评分 Story, 附带中文编辑结果与完整附加信息。"""

from __future__ import annotations

import hashlib
import json
from collections.abc import Collection
from datetime import datetime
from pathlib import Path
from typing import Any

from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from club_news.pipeline.selection import story_facts, story_news_items
from club_news.render.html import render_html
from club_news.render.markdown import render_markdown
from club_news.storage.models import (
    DailyReportRecord,
    NewsItemRecord,
    StoryDecisionRecord,
    StoryRecord,
    utcnow,
)

PUBLISH_LEVELS = ("main", "news", "brief")
SECTION_ORDER = ("headline", "news", "brief")


class ReportSource(BaseModel):
    model_config = ConfigDict(extra="forbid")

    source_name: str
    url: str


class ReportItem(BaseModel):
    model_config = ConfigDict(extra="forbid")

    title: str
    summary: str | None = None
    body: str | None = None
    publish_level: str
    importance: float
    confidence: float
    qualifier: bool = False
    delta: str = "new"
    sources: list[ReportSource] = Field(default_factory=list)
    published_at: str | None = None
    image_url: str | None = None
    category: str | None = None
    language: str | None = None
    translation_status: str = "raw"
    fact_count: int = 0


class DailyReportData(BaseModel):
    model_config = ConfigDict(extra="forbid")

    club_id: str
    report_date: str
    sections: dict[str, list[ReportItem]]


def build_daily_report(
    session: Session,
    *,
    club_id: str,
    report_date: str,
    outputs_root: Path,
    since: datetime | None = None,
    news_item_ids: Collection[str] | None = None,
    primary_subject_only: bool = False,
    snapshot_payload: dict[str, Any] | None = None,
) -> tuple[DailyReportRecord, dict[str, Path]]:
    """构建日报: 正文、附加信息与中文编辑结果一并写入。"""
    decisions = list(
        session.scalars(
            select(StoryDecisionRecord)
            .where(
                StoryDecisionRecord.club_id == club_id,
                StoryDecisionRecord.publish_level.in_(PUBLISH_LEVELS),
            )
            .order_by(StoryDecisionRecord.importance.desc())
        )
    )
    sections: dict[str, list[ReportItem]] = {"headline": [], "news": [], "brief": []}
    frozen = (
        {entry["story_id"]: entry for entry in snapshot_payload["items"]}
        if snapshot_payload
        else None
    )
    for decision in decisions:
        if frozen is not None and decision.story_id not in frozen:
            continue
        story = session.get(StoryRecord, decision.story_id)
        if story is None:
            continue
        if (
            primary_subject_only
            and story.data.get("club_relevance", {}).get("in_scope") is not True
        ):
            continue
        items = story_news_items(session, story.id, since=since, news_item_ids=news_item_ids)
        if not items:
            continue
        fact_count = len(
            story_facts(
                session,
                story.id,
                news_item_ids=[item.id for item in items]
                if news_item_ids is not None or since
                else None,
            )
        )
        sources = [ReportSource(source_name=item.source_id, url=item.url) for item in items]
        delta = "updated" if story.last_reported_at is not None else "new"
        body = story.body_zh or _latest_body(items)
        title = story.title_zh or story.title
        entry = frozen.get(story.id) if frozen is not None else None
        if entry is not None:
            title = entry.get("title_zh") or entry["title"]
            body = entry.get("body_zh") or entry.get("latest_body")
            sources = [ReportSource.model_validate(ref) for ref in entry["source_refs"]]
            fact_count = len(entry["fact_ids"])
        item = ReportItem(
            title=title,
            summary=story.delta_summary or (items[0].title if items else None),
            body=body,
            publish_level=decision.publish_level,
            importance=decision.importance,
            confidence=entry["confidence"] if entry else decision.confidence,
            qualifier=entry["qualifier"] if entry else decision.qualifier,
            delta=delta,
            sources=sources,
            published_at=_latest_time(items),
            image_url=_first_image(items),
            category=_first_category(items, story),
            language=_first_language(items),
            translation_status=story.edit_status,
            fact_count=int(fact_count or 0),
        )
        key = "headline" if decision.publish_level == "main" else decision.publish_level
        sections[key].append(item)
        story.last_reported_at = utcnow()
        story.delta_summary = f"{delta}: {title}"

    for section_items in sections.values():
        section_items.sort(
            key=lambda item: (item.published_at is None, item.published_at or ""),
            reverse=True,
        )

    report = DailyReportData(club_id=club_id, report_date=report_date, sections=sections)
    payload = report.model_dump(mode="json")
    paths = _write_outputs(outputs_root, report_date, payload)

    session.execute(
        delete(DailyReportRecord).where(
            DailyReportRecord.club_id == club_id,
            DailyReportRecord.report_date == report_date,
        )
    )
    record = DailyReportRecord(
        club_id=club_id,
        report_date=report_date,
        status="draft",
        data=payload,
        render_paths={name: str(path) for name, path in paths.items()},
    )
    session.add(record)
    session.flush()
    return record, paths


def _latest_body(items: list[NewsItemRecord]) -> str | None:
    ordered = sorted(
        items,
        key=lambda item: (item.published_at is not None, item.published_at or item.collected_at),
        reverse=True,
    )
    for item in ordered:
        if item.content:
            return item.content
    for item in ordered:
        if item.summary:
            return item.summary
    return None


def _latest_time(items: list[NewsItemRecord]) -> str | None:
    times = [item.published_at for item in items if item.published_at is not None]
    return max(times).isoformat() if times else None


def _first_image(items: list[NewsItemRecord]) -> str | None:
    return next((item.image_url for item in items if item.image_url), None)


def _first_category(items: list[NewsItemRecord], story: StoryRecord) -> str | None:
    return next((item.category for item in items if item.category), story.data.get("category"))


def _first_language(items: list[NewsItemRecord]) -> str | None:
    return next((item.language for item in items if item.language), None)


def _write_outputs(
    outputs_root: Path,
    report_date: str,
    payload: dict[str, Any],
) -> dict[str, Path]:
    out_dir = outputs_root / report_date / "inter"
    out_dir.mkdir(parents=True, exist_ok=True)

    json_path = out_dir / "daily-news.json"
    json_path.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    markdown_path = out_dir / "daily-news.md"
    markdown_path.write_text(render_markdown(payload), encoding="utf-8")
    html_path = out_dir / "daily-news.html"
    html_path.write_text(render_html(payload), encoding="utf-8")

    manifest = {
        "club_id": payload["club_id"],
        "report_date": report_date,
        "files": {path.name: _sha256(path) for path in (json_path, markdown_path, html_path)},
    }
    manifest_path = out_dir / "manifest.json"
    manifest_path.write_text(
        json.dumps(manifest, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )
    return {
        "json": json_path,
        "markdown": markdown_path,
        "html": html_path,
        "manifest": manifest_path,
    }


def _sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()
