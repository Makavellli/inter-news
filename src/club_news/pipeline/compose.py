"""Phase 11: Edition compose/render, 支持输入快照重放与旧 report 兼容。"""

from __future__ import annotations

import hashlib
import json
import re
from collections.abc import Collection
from datetime import datetime
from pathlib import Path
from typing import Any

from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from club_news.config.models import EditionProfileConfig, EditorialConfig, RenderTemplateConfig
from club_news.domain.edition import EditionItemSpec, EditionModuleSpec, EditionSpec
from club_news.pipeline.context import context_snapshot_id as _context_snapshot_id
from club_news.pipeline.editorial_checks import assign_photos
from club_news.pipeline.rank import _active_reviews, latest_rank_rules
from club_news.pipeline.snapshot import resolve_input_snapshot
from club_news.pipeline.stage_artifact import add_artifact_input, record_artifact
from club_news.render.edition import render_edition_html, render_edition_markdown
from club_news.render.templates import TemplateTheme, resolve_template_theme
from club_news.storage.models import (
    EditionItemRecord,
    EditionModuleRecord,
    EditionRunRecord,
    EditorialContextRecord,
    InputSnapshotRecord,
    RankDecisionRecord,
    RenderArtifactRecord,
    StageArtifactRecord,
)

SELECTED_LEVELS = ("main", "news", "brief")
DEFAULT_TEMPLATE = "daily-clean"
DEFAULT_RENDERER_VERSION = "1"
_TIER_INDEX = {"P0": 0, "P1": 1, "P2": 2, "P3": 3, "HOLD": 4}


def compose_edition(
    session: Session,
    *,
    club_id: str,
    business_date: str,
    outputs_root: Path,
    profile_id: str = "daily-default",
    profile_version: str | None = None,
    input_snapshot_id: str = "latest",
    context_snapshot_id: str | None = None,
    config_hash: str = "",
    as_of: datetime | None = None,
    since: datetime | None = None,
    input_run_id: str | None = None,
    source_run_id: str | None = None,
    authority_source_ids: set[str] | None = None,
    editorial: EditorialConfig | None = None,
    news_item_ids: Collection[str] | None = None,
) -> EditionRunRecord:
    """从固定输入快照生成 EditionSpec; 同身份只复用相同内容, 不覆盖历史。"""
    snapshot = resolve_input_snapshot(
        session,
        club_id=club_id,
        business_date=business_date,
        input_snapshot_id=input_snapshot_id,
        as_of=as_of,
        since=since,
        input_run_id=input_run_id,
        source_run_id=source_run_id,
        authority_source_ids=authority_source_ids,
        news_item_ids=news_item_ids,
        primary_subject_only=editorial.primary_subject_only if editorial else False,
    )
    if context_snapshot_id is None:
        context_snapshot_id = _context_snapshot_id(
            session, club_id=club_id, business_date=business_date
        )
    rank_rules = latest_rank_rules(session, club_id=club_id, business_date=business_date)
    profile_cfg = (
        next((profile for profile in editorial.profiles if profile.id == profile_id), None)
        if editorial
        else None
    )
    profile_version = profile_version or (profile_cfg.version if profile_cfg else "1")
    exclusions: dict[str, str] = {}
    payload = snapshot.payload
    if editorial and editorial.primary_subject_only:
        exclusions = {
            entry["story_id"]: "out_of_scope"
            for entry in payload.get("items", [])
            if (entry.get("club_relevance") or {}).get("in_scope") is not True
        }
        payload = {
            **payload,
            "items": [
                entry for entry in payload.get("items", []) if entry["story_id"] not in exclusions
            ],
        }
    if rank_rules is not None and editorial is not None:
        module_specs = _build_modules_from_rank(
            session,
            payload,
            club_id=club_id,
            business_date=business_date,
            rules_version=rank_rules,
            editorial=editorial,
            profile_cfg=profile_cfg,
            exclusions=exclusions,
        )
    else:
        module_specs = _build_modules(payload)
    # 幂等: 同一身份且内容一致时直接复用, 不无痕覆盖旧版本。
    existing = _find_edition(
        session,
        club_id=club_id,
        business_date=business_date,
        profile_id=profile_id,
        profile_version=profile_version,
        input_snapshot_id=snapshot.id,
    )
    photo_actions: list[dict[str, str]] = []
    existing_spec = _load_spec(session, existing) if existing is not None else None
    if existing_spec is None or existing_spec["modules"] != [
        module.model_dump(mode="json") for module in module_specs
    ]:
        entries = {entry["story_id"]: entry for entry in snapshot.payload["items"]}
        selected = [
            dict(entries[item.story_id])
            for module in module_specs
            for item in module.items
            if item.story_id and item.story_id in entries
        ]
        photo_actions = assign_photos(selected)
        assigned = {entry["story_id"]: entry for entry in selected}
        for module in module_specs:
            module.render_hints.pop("body_media", None)
            module.render_hints.update(_media_hints(module.items, assigned))
    if existing is not None and existing_spec is not None:
        current_modules = [module.model_dump(mode="json") for module in module_specs]
        if existing_spec["modules"] == current_modules:
            _write_selection_audit(
                snapshot, existing, module_specs, exclusions, outputs_root, photo_actions
            )
            return existing
        raise ValueError("同一 Edition 身份的内容已变化, 请指定新的 profile_version 保留旧稿")

    edition_run = EditionRunRecord(
        club_id=club_id,
        business_date=business_date,
        profile_id=profile_id,
        profile_version=profile_version,
        input_snapshot_id=snapshot.id,
        context_snapshot_id=context_snapshot_id,
        status="draft",
        schema_version="1",
        config_hash=config_hash,
    )
    session.add(edition_run)
    session.flush()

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
        input_snapshot_id=snapshot.id,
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
    _write_selection_audit(
        snapshot, edition_run, module_specs, exclusions, outputs_root, photo_actions
    )

    edition_scope = (
        f"{club_id}:{business_date}:{profile_id}:{profile_version}:{snapshot.id}:{edition_run.id}"
    )
    edition_artifact = record_artifact(
        session,
        artifact_type="edition",
        scope_key=edition_scope,
        content_hash=_sha256(payload),
        storage_ref=str(edition_path),
        config_hash=config_hash or None,
    )
    snapshot_artifact = record_artifact(
        session,
        artifact_type="input_snapshot",
        scope_key=snapshot.scope_key,
        content_hash=snapshot.content_hash,
        config_hash=config_hash or None,
    )
    add_artifact_input(
        session,
        output_artifact_id=edition_artifact.id,
        input_artifact_id=snapshot_artifact.id,
        role="input_snapshot",
    )
    session.flush()
    return edition_run


def _write_selection_audit(
    snapshot: InputSnapshotRecord,
    edition: EditionRunRecord,
    modules: list[EditionModuleSpec],
    exclusions: dict[str, str],
    outputs_root: Path,
    photo_actions: list[dict[str, str]],
) -> None:
    selected = {item.story_id for module in modules for item in module.items}
    coverage = snapshot.payload.get("coverage", {})
    dispositions = coverage.get("dispositions", {})
    candidates = coverage.get("candidates", snapshot.payload.get("items", []))
    selection = {
        "edition_id": edition.id,
        "input_snapshot_id": snapshot.id,
        "source_run_id": snapshot.source_run_id,
        "candidate_count": len(candidates),
        "selected_count": len(selected),
        "editorial_actions": [*coverage.get("editorial_actions", []), *photo_actions],
        "items": [
            {
                "story_id": entry["story_id"],
                "title": entry.get("title_zh") or entry.get("title"),
                "selected": entry["story_id"] in selected,
                "reason": "selected"
                if entry["story_id"] in selected
                else exclusions.get(
                    entry["story_id"],
                    dispositions.get(entry["story_id"], {}).get("reason", "not_ranked_or_hidden"),
                ),
                "coverage": dispositions.get(entry["story_id"]),
            }
            for entry in candidates
        ],
    }
    edition_dir = (
        outputs_root
        / edition.business_date
        / edition.club_id
        / "editions"
        / edition.profile_id
        / edition.id
    )
    edition_dir.mkdir(parents=True, exist_ok=True)
    (edition_dir / "selection.json").write_text(
        json.dumps(selection, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )


def load_edition_spec(session: Session, edition_id: str) -> dict[str, Any]:
    """按 Edition ID 读取稳定的 EditionSpec 字典, 供渲染/发布渠道复用。"""
    run = session.get(EditionRunRecord, edition_id)
    if run is None:
        raise ValueError(f"edition not found: {edition_id}")
    return _load_spec(session, run)


def render_edition_artifact(
    session: Session,
    *,
    edition_id: str,
    outputs_root: Path,
    formats: tuple[str, ...] = ("markdown", "html"),
    template_id: str = DEFAULT_TEMPLATE,
    template_version: str = "1",
    renderer_version: str = DEFAULT_RENDERER_VERSION,
    templates: list[RenderTemplateConfig] | None = None,
) -> dict[str, Path]:
    """对同一 Edition 做确定性渲染, 相同输入产出相同 hash。"""
    run = session.get(EditionRunRecord, edition_id)
    if run is None:
        raise ValueError(f"edition not found: {edition_id}")
    theme = resolve_template_theme(template_id, templates)
    spec = _load_spec(session, run)
    rendered: dict[str, Path] = {}
    base = outputs_root / run.business_date / run.club_id / "editions" / run.profile_id / run.id
    edition_artifact = session.scalar(
        select(StageArtifactRecord).where(
            StageArtifactRecord.artifact_type == "edition",
            StageArtifactRecord.scope_key.like(f"%:{edition_id}"),
        )
    )
    for fmt in formats:
        _replace_render_artifact(
            session, edition_id, fmt, template_id, template_version, renderer_version
        )
        text, ext = _render_text(fmt, spec, theme)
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
        render_artifact = record_artifact(
            session,
            artifact_type="render",
            scope_key=f"{edition_id}:{fmt}:{template_id}:{template_version}:{renderer_version}",
            content_hash=content_hash,
            storage_ref=str(path),
        )
        if edition_artifact is not None:
            add_artifact_input(
                session,
                output_artifact_id=render_artifact.id,
                input_artifact_id=edition_artifact.id,
                role="edition",
            )
        rendered[fmt] = path
    _write_manifest(session, run, theme, rendered, base)
    session.flush()
    return rendered


def _build_modules_from_rank(
    session: Session,
    payload: dict[str, Any],
    *,
    club_id: str,
    business_date: str,
    rules_version: str,
    editorial: EditorialConfig,
    profile_cfg: EditionProfileConfig | None = None,
    exclusions: dict[str, str] | None = None,
) -> list[EditionModuleSpec]:
    """按 RankDecision 与 Profile 模块容量生成内容模块。

    头条取全局最高层第一条; 比赛日(post_match/matchday)优先把比赛中心内容推为头条,
    并把比赛中心/发布会模块排在转会等模块之前; 头条条目从其来源模块移除, 避免重复。
    """
    exclusions = exclusions if exclusions is not None else {}
    entries = {
        item["story_id"]: item
        for item in payload.get("items", [])
        if isinstance(item, dict) and item.get("story_id")
    }
    rows = list(
        session.scalars(
            select(RankDecisionRecord).where(
                RankDecisionRecord.club_id == club_id,
                RankDecisionRecord.business_date == business_date,
                RankDecisionRecord.rules_version == rules_version,
            )
        )
    )
    module_hints = {module.id: module for module in editorial.modules}
    context_weights = {
        row.context_id: row.weight
        for row in session.scalars(
            select(EditorialContextRecord).where(
                EditorialContextRecord.club_id == club_id,
                EditorialContextRecord.business_date == business_date,
            )
        )
    }
    is_match_day = (
        max(context_weights.get("post_match", 0.0), context_weights.get("matchday", 0.0)) >= 0.5
    )
    grouped: dict[str, list[tuple[RankDecisionRecord, EditionItemSpec]]] = {}
    manual_modules = {
        review.story_id
        for review in _active_reviews(session, club_id, business_date)
        if review.action == "change_module"
    }
    for row in rows:
        if row.tier == "HOLD":
            exclusions[row.story_id] = "hold"
            continue
        entry = entries.get(row.story_id)
        if entry is None:
            continue
        module_id = (
            editorial.coverage.module_by_kind.get(entry.get("coverage_kind", ""), row.module_id)
            if row.story_id not in manual_modules
            else row.module_id
        )
        module = module_hints.get(module_id)
        min_tier = module.min_tier if module else "P3"
        if _TIER_INDEX.get(row.tier, 4) > _TIER_INDEX.get(min_tier, 4):
            exclusions[row.story_id] = "module_min_tier"
            continue
        item = _build_rank_item(entry, row)
        if item is None:
            exclusions[row.story_id] = "empty_title"
            continue
        grouped.setdefault(module_id, []).append((row, item))
    for module_id in grouped:
        grouped[module_id].sort(
            key=lambda pair: (
                _TIER_INDEX.get(pair[0].tier, 4),
                -pair[0].content_priority,
                pair[0].story_id,
            )
        )
    # Profile 模块容量: 空 dict 表示全部保留且不截断; 非空则只保留列出的模块并按容量截断
    capacity = profile_cfg.module_capacity if profile_cfg else {}
    if capacity:
        for mid, pairs in grouped.items():
            if mid not in capacity:
                exclusions.update({row.story_id: "profile_module_disabled" for row, _ in pairs})
        grouped = {mid: pairs for mid, pairs in grouped.items() if mid in capacity}
        for module_id, pairs in grouped.items():
            limit = capacity.get(module_id)
            if limit is not None:
                exclusions.update({row.story_id: "module_capacity" for row, _ in pairs[limit:]})
                grouped[module_id] = pairs[:limit]

    module_specs: list[EditionModuleSpec] = []
    headline: tuple[str, tuple[RankDecisionRecord, EditionItemSpec]] | None = None
    best_match: tuple[RankDecisionRecord, EditionItemSpec] | None = None
    best_result: tuple[RankDecisionRecord, EditionItemSpec] | None = None
    for module_id, pairs in grouped.items():
        if not pairs:
            continue
        candidate = next(
            (
                pair
                for pair in pairs
                if _headline_eligible(entries.get(pair[0].story_id, {}), editorial)
            ),
            None,
        )
        if candidate is None:
            continue
        if headline is None or _rank_better(candidate[0], headline[1][0]):
            headline = (module_id, candidate)
        if module_id == "match_center":
            if best_match is None or _rank_better(candidate[0], best_match[0]):
                best_match = candidate
            # 头条优先比赛结果(阶段0): 遍历模块内全部条目, 取优先度最高的结果条目
            for result_candidate in pairs:
                result_entry = entries.get(result_candidate[1].story_id, {})
                if not _headline_eligible(result_entry, editorial):
                    continue
                if _match_phase(_entry_text(result_entry), "match_center") != 0:
                    continue
                if best_result is None or _rank_better(result_candidate[0], best_result[0]):
                    best_result = result_candidate
                break
    # 比赛日: 比赛结果/事件优先作头条(领先于转会传闻); 其次比赛中心内容
    if is_match_day and best_result is not None:
        headline = ("match_center", best_result)
    elif is_match_day and best_match is not None:
        headline = ("match_center", best_match)
    if capacity.get("headline") == 0:
        headline = None
    if headline is not None:
        module_id, (row, item) = headline
        item.position = 0
        module_specs.append(
            EditionModuleSpec(
                module_id="headline",
                module_type="headline",
                title="今日头条",
                position=0,
                priority_tier="P0",
                render_hints=_media_hints([item], entries),
                items=[item],
            )
        )
        # 头条条目从其来源模块移除, 避免同一篇在正文模块重复出现
        source_pairs = grouped.get(module_id)
        if source_pairs:
            grouped[module_id] = [
                pair for pair in source_pairs if pair[1].story_id != item.story_id
            ]

    ordered = sorted(
        (mid for mid, pairs in grouped.items() if pairs),
        key=lambda mid: _module_order_key(mid, module_hints, context_weights, is_match_day),
    )
    for position, module_id in enumerate(ordered, start=1):
        module = module_hints.get(module_id)
        pairs = grouped[module_id]
        if module_id in ("match_center", "press_conference"):
            # 比赛类模块: 按比赛叙事阶段 + 原文发布时间排序(用中英双语标题识别阶段)
            pairs = sorted(
                pairs,
                key=lambda pair: (
                    _match_phase(_entry_text(entries.get(pair[1].story_id, {})), module_id),
                    entries.get(pair[1].story_id, {}).get("published_at") or "",
                    pair[1].story_id,
                ),
            )
        items = [item for _, item in pairs]
        for index, item in enumerate(items):
            item.position = index + 1
        module_specs.append(
            EditionModuleSpec(
                module_id=module_id,
                module_type=module_id,
                title=module.label if module else module_id,
                position=position,
                priority_tier=module.min_tier if module else "P3",
                render_hints=_media_hints(items, entries),
                items=items,
            )
        )
    return module_specs


def _headline_eligible(entry: dict[str, Any], editorial: EditorialConfig) -> bool:
    if float(entry.get("confidence") or 0.0) < editorial.headline_min_confidence:
        return False
    text = _entry_text(entry).casefold()
    return not editorial.headline_required_keywords or any(
        (re.search(r"\b" + re.escape(keyword.casefold()) + r"\b", text) is not None)
        if keyword.isascii()
        else keyword.casefold() in text
        for keyword in editorial.headline_required_keywords
    )


def _media_hints(
    items: list[EditionItemSpec], entries: dict[str, dict[str, Any]]
) -> dict[str, Any]:
    """正文配图作为 Edition 冻结的展示数据, 避免推送时回查最新图库。"""
    media = {
        str(item.story_id): entries.get(str(item.story_id), {}).get("body_media", [])
        for item in items
        if entries.get(str(item.story_id), {}).get("body_media")
    }
    return {"body_media": media} if media else {}


def _build_rank_item(entry: dict[str, Any], row: RankDecisionRecord) -> EditionItemSpec | None:
    """从快照条目与排序决策构造 Edition item。"""
    title = entry.get("title_zh") or entry.get("title") or ""
    if not title:
        return None
    body = entry.get("body_zh") or entry.get("latest_body")
    source_refs = entry.get("source_refs") or []
    fact_ids = entry.get("fact_ids") or []
    hash_input = title + (body or "") + json.dumps(source_refs, ensure_ascii=False)
    return EditionItemSpec(
        story_id=str(entry.get("story_id") or ""),
        position=row.rank_position or 0,
        title=str(title),
        body=str(body) if body is not None else None,
        confidence=float(entry.get("confidence") or 0.0),
        content_priority=row.content_priority,
        certainty_label=_certainty_label(entry),
        fact_refs=[str(ref) for ref in fact_ids],
        source_refs=[dict(ref) for ref in source_refs],
        content_hash=hashlib.sha256(hash_input.encode("utf-8")).hexdigest(),
    )


def _rank_better(left: RankDecisionRecord, right: RankDecisionRecord) -> bool:
    left_key = (_TIER_INDEX.get(left.tier, 4), -left.content_priority, left.story_id)
    right_key = (_TIER_INDEX.get(right.tier, 4), -right.content_priority, right.story_id)
    return left_key < right_key


def _module_order_key(
    module_id: str,
    module_hints: dict[str, Any],
    context_weights: dict[str, float],
    is_match_day: bool = False,
) -> tuple[float, int, str]:
    module = module_hints.get(module_id)
    boost = (
        max((context_weights.get(ctx, 0.0) for ctx in module.boost_contexts), default=0.0)
        if module
        else 0.0
    )
    # 比赛日: 比赛中心/发布会/采访模块强制领先于转会等其他模块
    if is_match_day and module_id in ("match_center", "press_conference"):
        boost = max(boost, 1.0)
    min_tier = module.min_tier if module else "P3"
    return (-boost, _TIER_INDEX.get(min_tier, 4), module_id)


# 比赛类模块内部按叙事阶段排序: 结果 > 事件/进球 > 球员反应 > 发布会 > 分析 > 名宿/媒体言论
# 结果判定用强信号词或比分, 避免 win/score/winning start 把球员反应误判为结果
_MATCH_RESULT_WORDS = (
    "beat",
    "defeat",
    "sconfitta",
    "victory",
    "vittoria",
    "pari",
    "draw",
)
_MATCH_REACTION_WORDS = (
    "backheel",
    "assists",
    "delighted",
    "start we wanted",
    "perfect evening",
    "proud",
    "happy",
)
_COACH_PRESS_WORDS = ("press conference", "conferenza stampa", "media day", "preview")
_COMMENT_WORDS = (
    "non ha dubbi",
    "promuove",
    "consiglia",
    "minaccia",
    "threat",
    "praise",
    "elogio",
    "come un padre",
    "rivela",
    "ha ragione",
)


def _entry_text(entry: dict[str, Any]) -> str:
    """组合原文标题与中文标题, 供比赛阶段识别(中英双语关键词都可用)。"""
    return f"{entry.get('title') or ''} {entry.get('title_zh') or ''}"


def _match_phase(title: str, module_id: str) -> int:
    """给比赛相关条目一个叙事阶段序号, 供模块内排序。"""
    lowered = title.lower()
    if module_id == "match_center":
        if _is_match_result(lowered):
            return 0
        if any(word in lowered for word in _MATCH_REACTION_WORDS):
            return 2
        return 1
    if module_id == "press_conference":
        if any(word in lowered for word in _COACH_PRESS_WORDS):
            return 3
        if any(word in lowered for word in _COMMENT_WORDS):
            return 5
        return 4
    return 99


def _is_match_result(lowered: str) -> bool:
    """是否比赛结果类条目: 命中强结果词或比分(如 4-1 / 3:0)。"""
    if any(word in lowered for word in _MATCH_RESULT_WORDS):
        return True
    return re.search(r"\d+\s*[-:]\s*\d+", lowered) is not None


def _build_modules(payload: dict[str, Any]) -> list[EditionModuleSpec]:
    """从冻结快照 items 按 publish_level 分模块(不含 LLM 决策)。"""
    module_specs: list[EditionModuleSpec] = []
    entries = [item for item in payload.get("items", []) if isinstance(item, dict)]
    for module_type, position in (("headline", 0), ("news", 1), ("brief", 2)):
        items: list[EditionItemSpec] = []
        for entry in entries:
            key = "headline" if entry.get("publish_level") == "main" else entry.get("publish_level")
            if key != module_type:
                continue
            item = _build_item(entry)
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
                    render_hints=_media_hints(
                        items, {entry["story_id"]: entry for entry in entries}
                    ),
                    items=items,
                )
            )
    return module_specs


def _build_item(entry: dict[str, Any]) -> EditionItemSpec | None:
    """从快照条目构造 Edition item, 只使用冻结内容, 不读未来数据。"""
    title = entry.get("title_zh") or entry.get("title") or ""
    if not title:
        return None
    body = entry.get("body_zh") or entry.get("latest_body")
    source_refs = entry.get("source_refs") or []
    fact_ids = entry.get("fact_ids") or []
    hash_input = title + (body or "") + json.dumps(source_refs, ensure_ascii=False)
    return EditionItemSpec(
        story_id=str(entry.get("story_id") or ""),
        position=0,
        title=str(title),
        body=str(body) if body is not None else None,
        confidence=float(entry.get("confidence") or 0.0),
        content_priority=float(entry.get("importance") or 0.0),
        certainty_label=_certainty_label(entry),
        fact_refs=[str(ref) for ref in fact_ids],
        source_refs=[dict(ref) for ref in source_refs],
        content_hash=hashlib.sha256(hash_input.encode("utf-8")).hexdigest(),
    )


def _certainty_label(entry: dict[str, Any]) -> str:
    """按来源角色与置信度给出可解释标签(官方来源由 authority 角色决定)。"""
    if entry.get("official"):
        return "官方已确认"
    if entry.get("qualifier"):
        return "据单一来源"
    confidence = float(entry.get("confidence") or 0.0)
    if confidence >= 0.9:
        return "高可信"
    if confidence >= 0.65:
        return "报道"
    if confidence >= 0.5:
        return "传闻"
    return "待核实"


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


def _render_text(
    fmt: str,
    spec: dict[str, object],
    theme: TemplateTheme,
) -> tuple[str, str]:
    if fmt == "markdown":
        return render_edition_markdown(spec, brand_title=theme.brand_title), "md"
    if fmt == "html":
        return render_edition_html(spec, theme=theme), "html"
    raise ValueError(f"unsupported format: {fmt}")


def _write_manifest(
    session: Session,
    run: EditionRunRecord,
    theme: TemplateTheme,
    rendered: dict[str, Path],
    base: Path,
) -> None:
    """写 Edition 渲染清单: 记录 Profile/模板/Renderer/输入快照与文件 hash。"""
    manifest = {
        "edition_id": run.id,
        "club_id": run.club_id,
        "business_date": run.business_date,
        "profile_id": run.profile_id,
        "profile_version": run.profile_version,
        "input_snapshot_id": run.input_snapshot_id,
        "template": theme.brand_title,
        "renderer_version": DEFAULT_RENDERER_VERSION,
        "config_hash": run.config_hash,
        "files": [
            {
                "format": fmt,
                "path": str(path),
                "content_hash": _sha256(path.read_text(encoding="utf-8")),
            }
            for fmt, path in sorted(rendered.items())
        ],
    }
    base.mkdir(parents=True, exist_ok=True)
    manifest_path = base / "manifest.json"
    manifest_path.write_text(
        json.dumps(manifest, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )


def _sha256(value: object) -> str:

    raw = value if isinstance(value, str) else json.dumps(value, ensure_ascii=False, sort_keys=True)
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()


def _find_edition(
    session: Session,
    *,
    club_id: str,
    business_date: str,
    profile_id: str,
    profile_version: str,
    input_snapshot_id: str,
) -> EditionRunRecord | None:
    """按 Edition 身份查询已存在版本。"""
    return session.scalar(
        select(EditionRunRecord).where(
            EditionRunRecord.club_id == club_id,
            EditionRunRecord.business_date == business_date,
            EditionRunRecord.profile_id == profile_id,
            EditionRunRecord.profile_version == profile_version,
            EditionRunRecord.input_snapshot_id == input_snapshot_id,
        )
    )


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
