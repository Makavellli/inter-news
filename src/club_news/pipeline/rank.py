"""Phase 13: 可解释排序决策(层级/分项/强规则/人工覆盖)。"""

from __future__ import annotations

import math
from datetime import UTC, datetime
from typing import Any

from sqlalchemy import delete, func, select
from sqlalchemy.orm import Session

from club_news.config.models import ContentModuleConfig, EditorialConfig, RankingConfig
from club_news.storage.models import (
    EditorialContextRecord,
    NewsItemRecord,
    RankDecisionRecord,
    ReviewActionRecord,
    StoryClassificationRecord,
    StoryDecisionRecord,
    StoryMemberRecord,
    StoryRecord,
    TransferCaseRecord,
    TransferClaimRecord,
)

SELECTED_LEVELS = ("main", "news", "brief")
_BASE_TIER = {"main": "P0", "news": "P1", "brief": "P3", "hold": "HOLD"}
_FAN_INTEREST = {"official": 0.9, "transfer": 0.85, "match": 0.75}
_NOVELTY = {"new": 0.8, "official": 0.9}


def rank_stories(
    session: Session,
    *,
    club_id: str,
    business_date: str,
    ranking: RankingConfig,
    editorial: EditorialConfig,
    authority_source_ids: set[str] | None = None,
) -> int:
    """为当日已选 Story 生成排序决策; 同规则版本幂等重建。"""
    session.execute(
        delete(RankDecisionRecord).where(
            RankDecisionRecord.club_id == club_id,
            RankDecisionRecord.business_date == business_date,
            RankDecisionRecord.rules_version == ranking.rules_version,
        )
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
    context_weights = _context_weights(session, club_id, business_date)
    classifications = {
        row.story_id: row
        for row in session.scalars(
            select(StoryClassificationRecord).where(StoryClassificationRecord.club_id == club_id)
        )
    }
    reviews = _active_reviews(session, club_id, business_date)
    hidden = {row.story_id for row in reviews if row.action == "hide"}
    tier_index = {tier: index for index, tier in enumerate(ranking.tier_order)}
    module_hints = {module.id: module for module in editorial.modules}
    transfer_cases = _transfer_case_map(session, club_id)

    pending: list[RankDecisionRecord] = []
    for decision in decisions:
        if decision.story_id in hidden:
            continue
        classification = classifications.get(decision.story_id)
        official = _is_official(session, decision.story_id, authority_source_ids)
        module_id = _module_for(reviews, decision.story_id, classification, editorial)
        tier, hits = _strong_tier(
            decision, classification, official, module_id, ranking, tier_index
        )
        tier = _review_tier(reviews, decision.story_id, tier, ranking.tier_order)
        breakdown, priority = _content_priority(
            session,
            decision,
            classification,
            official,
            module_id,
            ranking,
            context_weights,
            module_hints,
            transfer_cases.get(decision.story_id),
        )
        pending.append(
            RankDecisionRecord(
                club_id=club_id,
                business_date=business_date,
                story_id=decision.story_id,
                module_id=module_id,
                tier=tier,
                rank_position=None,
                content_priority=round(priority, 4),
                breakdown=breakdown,
                strong_rule_hits=hits,
                rules_version=ranking.rules_version,
            )
        )
        session.add(pending[-1])

    _assign_positions(pending, tier_index, module_hints)
    session.flush()
    return len(pending)


def latest_rank_rules(session: Session, *, club_id: str, business_date: str) -> str | None:
    """取当日最新的排序规则版本; 无排序记录时返回 None。"""
    return session.scalar(
        select(RankDecisionRecord.rules_version)
        .where(
            RankDecisionRecord.club_id == club_id,
            RankDecisionRecord.business_date == business_date,
        )
        .order_by(RankDecisionRecord.created_at.desc())
        .limit(1)
    )


def _context_weights(session: Session, club_id: str, business_date: str) -> dict[str, float]:
    return {
        row.context_id: row.weight
        for row in session.scalars(
            select(EditorialContextRecord).where(
                EditorialContextRecord.club_id == club_id,
                EditorialContextRecord.business_date == business_date,
            )
        )
    }


def _active_reviews(session: Session, club_id: str, business_date: str) -> list[ReviewActionRecord]:
    now = datetime.now(UTC)
    rows = list(
        session.scalars(
            select(ReviewActionRecord)
            .where(
                ReviewActionRecord.club_id == club_id,
                ReviewActionRecord.business_date == business_date,
                (ReviewActionRecord.expires_at.is_(None)) | (ReviewActionRecord.expires_at > now),
            )
            .order_by(ReviewActionRecord.created_at.desc(), ReviewActionRecord.id.desc())
        )
    )
    # 最新动作优先; reset 是审计边界, 不删除旧动作也不再让其参与本次排序。
    reset_stories: set[str] = set()
    active: list[ReviewActionRecord] = []
    for row in rows:
        if row.story_id in reset_stories:
            continue
        if row.action == "reset":
            reset_stories.add(row.story_id)
        else:
            active.append(row)
    return active


def _is_official(session: Session, story_id: str, authority_source_ids: set[str] | None) -> bool:
    authority = authority_source_ids or set()
    member_ids = [
        row.news_item_id
        for row in session.scalars(
            select(StoryMemberRecord).where(StoryMemberRecord.story_id == story_id)
        )
    ]
    if not member_ids:
        return False
    items = list(session.scalars(select(NewsItemRecord).where(NewsItemRecord.id.in_(member_ids))))
    return any(item.source_id in authority for item in items)


def _module_for(
    reviews: list[ReviewActionRecord],
    story_id: str,
    classification: StoryClassificationRecord | None,
    editorial: EditorialConfig,
) -> str:
    for review in reviews:
        if review.story_id == story_id and review.action == "change_module" and review.module_id:
            return review.module_id
    category = classification.category if classification else "general"
    return editorial.category_to_module.get(category, "general_news")


def _strong_tier(
    decision: StoryDecisionRecord,
    classification: StoryClassificationRecord | None,
    official: bool,
    module_id: str,
    ranking: RankingConfig,
    tier_index: dict[str, int],
) -> tuple[str, list[str]]:
    hits: list[str] = []
    matched_tiers: list[str] = []
    for rule in ranking.strong_rules:
        if rule.category and (classification is None or classification.category != rule.category):
            continue
        if rule.module and rule.module != module_id:
            continue
        if rule.official is not None and rule.official != official:
            continue
        if rule.confidence_lt is not None and not (decision.confidence < rule.confidence_lt):
            continue
        if rule.confidence_gte is not None and not (decision.confidence >= rule.confidence_gte):
            continue
        hits.append(rule.id)
        matched_tiers.append(rule.tier)
    if not matched_tiers:
        return _BASE_TIER.get(decision.publish_level, "HOLD"), []
    if "HOLD" in matched_tiers:
        return "HOLD", hits
    best = min(matched_tiers, key=lambda tier: tier_index.get(tier, len(tier_index)))
    return best, hits


def _review_tier(
    reviews: list[ReviewActionRecord],
    story_id: str,
    tier: str,
    tier_order: list[str],
) -> str:
    for review in reviews:
        if review.story_id != story_id:
            continue
        if review.action not in ("pin", "boost", "demote"):
            continue
        # HOLD 是资格闸门, 人工层级调整不能将待核实内容改为可发布。
        if tier == "HOLD" or tier not in tier_order:
            return tier
        if review.action == "pin":
            return tier_order[0]
        if review.action == "boost" and tier in tier_order:
            return tier_order[max(0, tier_order.index(tier) - 1)]
        if review.action == "demote" and tier in tier_order:
            return tier_order[min(len(tier_order) - 1, tier_order.index(tier) + 1)]
    return tier


def _content_priority(
    session: Session,
    decision: StoryDecisionRecord,
    classification: StoryClassificationRecord | None,
    official: bool,
    module_id: str,
    ranking: RankingConfig,
    context_weights: dict[str, float],
    module_hints: dict[str, ContentModuleConfig],
    transfer_case: TransferCaseRecord | None = None,
) -> tuple[dict[str, Any], float]:
    story = session.get(StoryRecord, decision.story_id)
    weights = ranking.weights
    context_match = _context_match(module_id, module_hints, context_weights)
    urgency = _urgency(context_weights, classification)
    freshness = _freshness(story, ranking.freshness.half_life_hours)
    delta_novelty = _NOVELTY.get(story.status if story else "", 0.5)
    team_scope = (
        ranking.team_scope_weights.get(classification.team_scope, 0.5) if classification else 0.5
    )
    fan_interest = _FAN_INTEREST.get(
        classification.category if classification else "general",
        ranking.default_fan_interest,
    )
    factors = {
        "base_importance": min(1.0, decision.importance / 100.0),
        "context_match": context_match,
        "urgency": urgency,
        "freshness": freshness,
        "delta_novelty": delta_novelty,
        "team_scope": team_scope,
        "fan_interest": fan_interest,
        "diversity_adjustment": 0.5,
    }
    priority = 100.0 * sum(weights.get(name, 0.0) * value for name, value in factors.items())
    breakdown = {
        "factors": factors,
        "weights": {name: weights.get(name, 0.0) for name in factors},
        "official": official,
        "module": module_id,
        "topics": list(classification.topics) if classification else [],
    }
    if transfer_case is not None:
        claim_count = session.scalar(
            select(func.count())
            .select_from(TransferClaimRecord)
            .where(TransferClaimRecord.case_id == transfer_case.id)
        )
        breakdown["transfer"] = {
            "case_id": transfer_case.id,
            "stage": transfer_case.current_stage,
            "claim_count": int(claim_count or 0),
            "direction": transfer_case.direction,
        }
    return breakdown, priority


def _transfer_case_map(session: Session, club_id: str) -> dict[str, TransferCaseRecord]:
    """按 Story 建立 转会 Case 映射, 供排序与 Edition 输出引用。"""
    mapping: dict[str, TransferCaseRecord] = {}
    for case in session.scalars(
        select(TransferCaseRecord).where(TransferCaseRecord.club_id == club_id)
    ):
        for story_id in case.story_ids or []:
            mapping.setdefault(str(story_id), case)
    return mapping


def _context_match(
    module_id: str,
    module_hints: dict[str, Any],
    context_weights: dict[str, float],
) -> float:
    module = module_hints.get(module_id)
    boost = module.boost_contexts if module else []
    if boost:
        values = [context_weights.get(ctx, 0.0) for ctx in boost]
        return max(values) if values else 0.0
    values = list(context_weights.values())
    return (max(values) * 0.5) if values else 0.0


def _urgency(
    context_weights: dict[str, float], classification: StoryClassificationRecord | None
) -> float:
    if context_weights.get("crisis_or_breaking", 0.0) >= 0.5:
        return 1.0
    if (
        classification is not None
        and classification.category == "transfer"
        and context_weights.get("transfer_window", 0.0) >= 0.5
    ):
        return 0.8
    return 0.5


def _freshness(story: StoryRecord | None, half_life_hours: float) -> float:
    if story is None or story.first_seen_at is None:
        return 1.0
    hours = max(0.0, (datetime.now(UTC) - story.first_seen_at).total_seconds() / 3600.0)
    return math.exp(-hours / half_life_hours)


def _assign_positions(
    rows: list[RankDecisionRecord],
    tier_index: dict[str, int],
    module_hints: dict[str, Any],
) -> None:
    """按模块分组: 层级优先, 同层按 content_priority 排序, 并做主题多样性衰减。"""
    by_module: dict[str, list[RankDecisionRecord]] = {}
    for row in rows:
        by_module.setdefault(row.module_id, []).append(row)
    for _module_id, module_rows in by_module.items():
        seen_topics: set[str] = set()
        for row in sorted(
            module_rows,
            key=lambda r: (
                tier_index.get(r.tier, len(tier_index)),
                -r.content_priority,
                r.story_id,
            ),
        ):
            topics = set(row.breakdown.get("topics", []))
            dup = topics & seen_topics
            if dup:
                factors = dict(row.breakdown["factors"])
                factors["diversity_adjustment"] = 0.35
                row.breakdown = {**row.breakdown, "factors": factors}
                row.content_priority = round(
                    100.0
                    * sum(
                        row.breakdown["weights"].get(name, 0.0) * value
                        for name, value in factors.items()
                    ),
                    4,
                )
            seen_topics.update(topics)
        ordered = sorted(
            module_rows,
            key=lambda r: (
                tier_index.get(r.tier, len(tier_index)),
                -r.content_priority,
                r.story_id,
            ),
        )
        for position, row in enumerate(ordered, start=1):
            row.rank_position = position
