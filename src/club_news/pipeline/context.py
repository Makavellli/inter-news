"""Phase 13: Editorial Context 计算、人工覆盖与快照 ID。"""

from __future__ import annotations

import hashlib
import json
from datetime import UTC, datetime
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from club_news.config.models import ContextsConfig, MatchConfig
from club_news.pipeline.match import fixture_context_signals
from club_news.storage.models import EditorialContextRecord, StoryClassificationRecord

HUMAN_SOURCE = "human_override"


def build_editorial_contexts(
    session: Session,
    *,
    club_id: str,
    business_date: str,
    rules: ContextsConfig,
    match_rules: MatchConfig | None = None,
) -> list[EditorialContextRecord]:
    """按信号计算可叠加 Context; 人工覆盖行保留, 自动行幂等重建。

    match_rules 提供时, 赛程(赛前/比赛日/赛后)与国脚征召会作为强信号合并。
    """
    existing = list(
        session.scalars(
            select(EditorialContextRecord).where(
                EditorialContextRecord.club_id == club_id,
                EditorialContextRecord.business_date == business_date,
                EditorialContextRecord.rules_version == rules.rules_version,
            )
        )
    )
    human_rows = {
        row.context_id: row for row in existing if row.evidence.get("source") == HUMAN_SOURCE
    }
    for row in existing:
        if row.context_id not in human_rows:
            session.delete(row)

    counts: dict[str, int] = {}
    for category, count in session.execute(
        select(StoryClassificationRecord.category, func.count())
        .where(StoryClassificationRecord.club_id == club_id)
        .group_by(StoryClassificationRecord.category)
    ).all():
        counts[str(category)] = int(count)
    rows: list[EditorialContextRecord] = []
    for ctx in rules.contexts:
        if ctx.id == rules.regular_context_id:
            continue  # 常规日最后按阈值兜底
        if ctx.id in human_rows:
            rows.append(human_rows[ctx.id])
            continue
        weight, evidence = _context_weight(ctx.id, ctx.default_weight, ctx.signals, counts)
        row = EditorialContextRecord(
            club_id=club_id,
            business_date=business_date,
            context_id=ctx.id,
            label=ctx.label,
            weight=round(weight, 4),
            evidence=evidence,
            rules_version=rules.rules_version,
        )
        session.add(row)
        rows.append(row)

    if match_rules is not None:
        _merge_fixture_signals(
            rows, session, club_id=club_id, business_date=business_date, rules=match_rules
        )

    active = [row for row in rows if row.weight >= rules.strong_threshold]
    regular = next((ctx for ctx in rules.contexts if ctx.id == rules.regular_context_id), None)
    if regular is not None and not active:
        if regular.id in human_rows:
            rows.append(human_rows[regular.id])
        else:
            row = EditorialContextRecord(
                club_id=club_id,
                business_date=business_date,
                context_id=regular.id,
                label=regular.label,
                weight=rules.regular_weight,
                evidence={"source": "default", "reason": "no strong context active"},
                rules_version=rules.rules_version,
            )
            session.add(row)
            rows.append(row)
    session.flush()
    return rows


def apply_context_override(
    session: Session,
    *,
    club_id: str,
    business_date: str,
    context_id: str,
    weight: float,
    operator: str,
    reason: str | None = None,
    rules: ContextsConfig,
) -> EditorialContextRecord:
    """人工覆盖某 Context 权重, 保留操作者与原因(可审计)。"""
    context = next((ctx for ctx in rules.contexts if ctx.id == context_id), None)
    if context is None:
        raise ValueError(f"unknown context: {context_id}")
    existing = session.scalar(
        select(EditorialContextRecord).where(
            EditorialContextRecord.club_id == club_id,
            EditorialContextRecord.business_date == business_date,
            EditorialContextRecord.context_id == context_id,
            EditorialContextRecord.rules_version == rules.rules_version,
        )
    )
    if existing is None:
        existing = EditorialContextRecord(
            club_id=club_id,
            business_date=business_date,
            context_id=context_id,
            label=context.label,
            rules_version=rules.rules_version,
        )
        session.add(existing)
    existing.weight = weight
    existing.evidence = {
        "source": HUMAN_SOURCE,
        "operator": operator,
        "reason": reason or "",
        "updated_at": datetime.now(UTC).isoformat(),
    }
    session.flush()
    return existing


def context_snapshot_id(session: Session, *, club_id: str, business_date: str) -> str | None:
    """把当日 Context 权重集哈希为 context_snapshot_id; 无记录时返回 None。"""
    rows = list(
        session.scalars(
            select(EditorialContextRecord).where(
                EditorialContextRecord.club_id == club_id,
                EditorialContextRecord.business_date == business_date,
            )
        )
    )
    if not rows:
        return None
    payload = sorted((row.context_id, row.weight, row.rules_version) for row in rows)
    raw = json.dumps(payload, ensure_ascii=False, sort_keys=True)
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()


def _merge_fixture_signals(
    rows: list[EditorialContextRecord],
    session: Session,
    *,
    club_id: str,
    business_date: str,
    rules: MatchConfig,
) -> None:
    """把赛程/征召信号合并进自动行: 权重取 max, 证据追加, 缺失行补建。"""
    by_id = {row.context_id: row for row in rows}
    for context_id, (weight, evidence) in fixture_context_signals(
        session, club_id=club_id, business_date=business_date, rules=rules
    ).items():
        row = by_id.get(context_id)
        if row is None:
            row = EditorialContextRecord(
                club_id=club_id,
                business_date=business_date,
                context_id=context_id,
                label=context_id,
                weight=weight,
                rules_version="1",
            )
            session.add(row)
            rows.append(row)
            by_id[context_id] = row
            continue
        row.weight = max(row.weight, weight)
        row.evidence = {**row.evidence, "fixture": evidence}


def _context_weight(
    context_id: str,
    default_weight: float,
    signals: list[Any],
    counts: dict[str, int],
) -> tuple[float, dict[str, Any]]:
    """按信号取最大权重; 证据记录命中信号。"""
    weight = default_weight
    evidence: dict[str, Any] = {"source": "default", "signals": []}
    for signal in signals:
        if signal.type == "story_density" and signal.category:
            count = counts.get(signal.category, 0)
            if count >= signal.min_count:
                weight = max(weight, signal.weight)
                evidence["source"] = "story_density"
                evidence["signals"].append(
                    {
                        "type": "story_density",
                        "category": signal.category,
                        "count": count,
                        "min_count": signal.min_count,
                    }
                )
        elif signal.type == "manual":
            evidence["signals"].append({"type": "manual", "weight": signal.weight})
    return weight, evidence
