# 中文业务说明: 从已评分 Story 构建结构化日报并渲染。

"""Daily report builder: select scored stories and render JSON/Markdown/HTML."""

from __future__ import annotations

import hashlib
import json
from pathlib import Path
from typing import Any

from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from club_news.render.html import render_html
from club_news.render.markdown import render_markdown
from club_news.storage.models import (
    DailyReportRecord,
    NewsItemRecord,
    StoryDecisionRecord,
    StoryMemberRecord,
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
    publish_level: str
    importance: float
    confidence: float
    qualifier: bool = False
    delta: str = "new"
    sources: list[ReportSource] = Field(default_factory=list)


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
) -> tuple[DailyReportRecord, dict[str, Path]]:
    """Build the report, write outputs and persist the record."""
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
    for decision in decisions:
        story = session.get(StoryRecord, decision.story_id)
        if story is None:
            continue
        member_ids = [
            row.news_item_id
            for row in session.scalars(
                select(StoryMemberRecord).where(StoryMemberRecord.story_id == story.id)
            )
        ]
        items = (
            list(session.scalars(select(NewsItemRecord).where(NewsItemRecord.id.in_(member_ids))))
            if member_ids
            else []
        )
        sources = [ReportSource(source_name=item.source_id, url=item.url) for item in items]
        delta = "updated" if story.last_reported_at is not None else "new"
        item = ReportItem(
            title=story.title,
            summary=story.delta_summary or (items[0].title if items else None),
            publish_level=decision.publish_level,
            importance=decision.importance,
            confidence=decision.confidence,
            qualifier=decision.qualifier,
            delta=delta,
            sources=sources,
        )
        key = "headline" if decision.publish_level == "main" else decision.publish_level
        sections[key].append(item)
        story.last_reported_at = utcnow()
        story.delta_summary = f"{delta}: {story.title}"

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
