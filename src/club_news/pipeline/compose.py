"""Phase 11: Edition compose/render, 与旧 report 兼容。"""

from __future__ import annotations

import hashlib
import json
from pathlib import Path

from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from club_news.domain.edition import EditionItemSpec, EditionModuleSpec, EditionSpec
from club_news.pipeline.stage_artifact import record_artifact
from club_news.render.edition import render_edition_html, render_edition_markdown
from club_news.storage.models import (
    EditionItemRecord,
    EditionModuleRecord,
    EditionRunRecord,
    FactRecord,
    NewsItemRecord,
    RenderArtifactRecord,
    StoryDecisionRecord,
    StoryMemberRecord,
    StoryRecord,
)

SELECTED_LEVELS = ("main", "news", "brief")
DEFAULT_TEMPLATE = "daily-clean"
DEFAULT_RENDERER_VERSION = "1"


def compose_edition(
    session: Session,
    *,
    club_id: str,
    business_date: str,
    outputs_root: Path,
    profile_id: str = "daily-default",
    profile_version: str = "1",
    input_snapshot_id: str = "latest",
    context_snapshot_id: str | None = None,
    config_hash: str = "",
) -> EditionRunRecord:
    """从已评分 Story 生成 EditionSpec 并持久化, 幂等替换同一身份 Edition。"""
    _replace_edition(
        session,
        club_id=club_id,
        business_date=business_date,
        profile_id=profile_id,
        profile_version=profile_version,
        input_snapshot_id=input_snapshot_id,
    )
    decisions = list(
        session.scalars(
            select(StoryDecisionRecord)
            .where(
                StoryDecisionRecord.club_id == club_id,
                StoryDecisionRecord.publish_level.in_(SELECTED_LEVELS),
            )
            .order_by(StoryDecisionRecord.importance.desc())
        )
    )
    edition_run = EditionRunRecord(
        club_id=club_id,
        business_date=business_date,
        profile_id=profile_id,
        profile_version=profile_version,
        input_snapshot_id=input_snapshot_id,
        context_snapshot_id=context_snapshot_id,
        status="draft",
        schema_version="1",
        config_hash=config_hash,
    )
    session.add(edition_run)
    session.flush()

    module_specs = _build_modules(session, decisions)
    for module in module_specs:
        module_record = EditionModuleRecord(
            edition_id=edition_run.id,
            module_id=module.module_id,
            module_type=module.module_type,
            title=module.title,
            position=module.position,
            priority_tier=module.priority_tier,
            render_hints=module.render_hints,
        )
        session.add(module_record)
        session.flush()
        for item in module.items:
            session.add(
                EditionItemRecord(
                    edition_module_id=module_record.id,
                    story_id=item.story_id,
                    position=item.position,
                    title=item.title,
                    body=item.body,
                    confidence=item.confidence,
                    content_priority=item.content_priority,
                    certainty_label=item.certainty_label,
                    fact_refs=item.fact_refs,
                    source_refs=item.source_refs,
                    content_hash=item.content_hash,
                )
            )

    spec = EditionSpec(
        edition_id=edition_run.id,
        club_id=club_id,
        business_date=business_date,
        profile_id=profile_id,
        profile_version=profile_version,
        input_snapshot_id=input_snapshot_id,
        context_snapshot_id=context_snapshot_id,
        schema_version="1",
        config_hash=config_hash,
        modules=module_specs,
    )
    payload = spec.model_dump(mode="json")
    edition_dir = outputs_root / business_date / club_id / "editions" / profile_id / edition_run.id
    edition_dir.mkdir(parents=True, exist_ok=True)
    edition_path = edition_dir / "edition.json"
    edition_path.write_text(
        json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )

    record_artifact(
        session,
        artifact_type="edition",
        scope_key=f"{club_id}:{business_date}:{profile_id}:{profile_version}:{input_snapshot_id}",
        content_hash=_sha256(payload),
        storage_ref=str(edition_path),
        config_hash=config_hash or None,
    )
    session.flush()
    return edition_run


def render_edition_artifact(
    session: Session,
    *,
    edition_id: str,
    outputs_root: Path,
    formats: tuple[str, ...] = ("markdown", "html"),
    template_id: str = DEFAULT_TEMPLATE,
    template_version: str = "1",
    renderer_version: str = DEFAULT_RENDERER_VERSION,
) -> dict[str, Path]:
    """对同一 Edition 做确定性渲染, 相同输入产出相同 hash。"""
    run = session.get(EditionRunRecord, edition_id)
    if run is None:
        raise ValueError(f"edition not found: {edition_id}")
    spec = _load_spec(session, run)
    rendered: dict[str, Path] = {}
    base = outputs_root / run.business_date / run.club_id / "editions" / run.profile_id / run.id
    for fmt in formats:
        _replace_render_artifact(
            session, edition_id, fmt, template_id, template_version, renderer_version
        )
        text, ext = _render_text(fmt, spec)
        out_dir = base / fmt
        out_dir.mkdir(parents=True, exist_ok=True)
        path = out_dir / f"{template_id}.{ext}"
        path.write_text(text, encoding="utf-8")
        content_hash = _sha256(text)
        session.add(
            RenderArtifactRecord(
                edition_id=edition_id,
                format=fmt,
                template_id=template_id,
                template_version=template_version,
                renderer_version=renderer_version,
                path=str(path),
                content_hash=content_hash,
                status="done",
            )
        )
        record_artifact(
            session,
            artifact_type="render",
            scope_key=f"{edition_id}:{fmt}:{template_id}:{template_version}:{renderer_version}",
            content_hash=content_hash,
            storage_ref=str(path),
        )
        rendered[fmt] = path
    session.flush()
    return rendered


def _build_modules(
    session: Session, decisions: list[StoryDecisionRecord]
) -> list[EditionModuleSpec]:
    module_specs: list[EditionModuleSpec] = []
    for module_type, position in (("headline", 0), ("news", 1), ("brief", 2)):
        items = []
        for decision in decisions:
            key = "headline" if decision.publish_level == "main" else decision.publish_level
            if key != module_type:
                continue
            item = _build_item(session, decision)
            if item is not None:
                items.append(item)
        if items:
            module_specs.append(
                EditionModuleSpec(
                    module_id=module_type,
                    module_type=module_type,
                    title={"headline": "今日头条", "news": "新闻", "brief": "简讯"}[module_type],
                    position=position,
                    priority_tier=module_type,
                    render_hints={},
                    items=items,
                )
            )
    return module_specs


def _build_item(
    session: Session,
    decision: StoryDecisionRecord,
) -> EditionItemSpec | None:
    story = session.get(StoryRecord, decision.story_id)
    if story is None:
        return None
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
    fact_ids = list(session.scalars(select(FactRecord.id).where(FactRecord.story_id == story.id)))
    body = story.body_zh or _latest_body(items)
    title = story.title_zh or story.title
    source_refs = [{"source_name": item.source_id, "url": item.url} for item in items]
    hash_input = title + (body or "") + json.dumps(source_refs, ensure_ascii=False)
    return EditionItemSpec(
        story_id=story.id,
        position=0,
        title=title,
        body=body,
        confidence=decision.confidence,
        content_priority=decision.importance,
        certainty_label=_certainty_label(decision, items),
        fact_refs=fact_ids,
        source_refs=source_refs,
        content_hash=hashlib.sha256(hash_input.encode("utf-8")).hexdigest(),
    )


def _certainty_label(
    decision: StoryDecisionRecord,
    items: list[NewsItemRecord],
) -> str:
    if any(item.source_id == "inter_official_news" for item in items):
        return "官方已确认"
    if decision.qualifier:
        return "据单一来源"
    if decision.confidence >= 0.9:
        return "高可信"
    if decision.confidence >= 0.65:
        return "报道"
    if decision.confidence >= 0.5:
        return "传闻"
    return "待核实"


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


def _load_spec(session: Session, run: EditionRunRecord) -> dict[str, object]:
    modules = list(
        session.scalars(
            select(EditionModuleRecord)
            .where(EditionModuleRecord.edition_id == run.id)
            .order_by(EditionModuleRecord.position)
        )
    )
    module_specs: list[EditionModuleSpec] = []
    for module in modules:
        items = list(
            session.scalars(
                select(EditionItemRecord)
                .where(EditionItemRecord.edition_module_id == module.id)
                .order_by(EditionItemRecord.position)
            )
        )
        module_specs.append(
            EditionModuleSpec(
                module_id=module.module_id,
                module_type=module.module_type,
                title=module.title,
                position=module.position,
                priority_tier=module.priority_tier,
                render_hints=module.render_hints,
                items=[
                    EditionItemSpec(
                        story_id=item.story_id,
                        position=item.position,
                        title=item.title,
                        body=item.body,
                        confidence=item.confidence,
                        content_priority=item.content_priority,
                        certainty_label=item.certainty_label,
                        fact_refs=item.fact_refs,
                        source_refs=item.source_refs,
                        content_hash=item.content_hash,
                    )
                    for item in items
                ],
            )
        )
    return EditionSpec(
        edition_id=run.id,
        club_id=run.club_id,
        business_date=run.business_date,
        profile_id=run.profile_id,
        profile_version=run.profile_version,
        input_snapshot_id=run.input_snapshot_id,
        context_snapshot_id=run.context_snapshot_id,
        schema_version=run.schema_version,
        config_hash=run.config_hash,
        modules=module_specs,
    ).model_dump(mode="json")


def _render_text(fmt: str, spec: dict[str, object]) -> tuple[str, str]:
    if fmt == "markdown":
        return render_edition_markdown(spec), "md"
    if fmt == "html":
        return render_edition_html(spec), "html"
    raise ValueError(f"unsupported format: {fmt}")


def _sha256(value: object) -> str:
    raw = value if isinstance(value, str) else json.dumps(value, ensure_ascii=False, sort_keys=True)
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()


def _replace_edition(
    session: Session,
    *,
    club_id: str,
    business_date: str,
    profile_id: str,
    profile_version: str,
    input_snapshot_id: str,
) -> None:
    existing = session.scalar(
        select(EditionRunRecord).where(
            EditionRunRecord.club_id == club_id,
            EditionRunRecord.business_date == business_date,
            EditionRunRecord.profile_id == profile_id,
            EditionRunRecord.profile_version == profile_version,
            EditionRunRecord.input_snapshot_id == input_snapshot_id,
        )
    )
    if existing is not None:
        session.delete(existing)
        session.flush()


def _replace_render_artifact(
    session: Session,
    edition_id: str,
    fmt: str,
    template_id: str,
    template_version: str,
    renderer_version: str,
) -> None:
    session.execute(
        delete(RenderArtifactRecord).where(
            RenderArtifactRecord.edition_id == edition_id,
            RenderArtifactRecord.format == fmt,
            RenderArtifactRecord.template_id == template_id,
            RenderArtifactRecord.template_version == template_version,
            RenderArtifactRecord.renderer_version == renderer_version,
        )
    )
    session.flush()
