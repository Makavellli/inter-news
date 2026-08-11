"""Phase 14: Transfer Case/Claim 账本与可解释概率快照。

确定性规则优先; LLM 只做受限补充(当前未启用)。转载按 origin 合并,
aborted_external 等外因中止不处罚消息来源。
"""

from __future__ import annotations

import hashlib
import re
from datetime import UTC, datetime

from sqlalchemy import select
from sqlalchemy.orm import Session

from club_news.config.models import TransferRules
from club_news.storage.models import (
    NewsItemRecord,
    ProvenanceEdgeRecord,
    StoryClassificationRecord,
    StoryMemberRecord,
    TransferCaseRecord,
    TransferClaimEvidenceRecord,
    TransferClaimOutcomeRecord,
    TransferClaimRecord,
    TransferProbabilitySnapshotRecord,
)

_STAGE_ORDER = [
    "rumor",
    "contact",
    "negotiation",
    "bid",
    "agreement",
    "travel_medical",
    "signed",
    "official",
]
_TERMINAL_STAGES = {"refuted", "stalled", "aborted", "aborted_external"}
_NEGATIVE_OUTCOMES = {"refuted", "fabricated_or_unfounded"}
_PENALTY_OUTCOMES = _NEGATIVE_OUTCOMES

_PLAYER_PATTERNS: tuple[tuple[re.Pattern[str], str], ...] = (
    (
        re.compile(
            r"inter (?:officially\s+)?(?:announce\w*|confirm\w*|unveil\w*)\s+"
            r"(?:(?:the )?signing of|(?:the )?deal for|(?:the )?arrival of)\s+"
            r"(?P<player>(?-i:[A-Z][A-Za-zÀ-ÿ'\-]*)(?:[ \t]+(?-i:[A-Z][A-Za-zÀ-ÿ'\-]*)){0,2})",
            re.IGNORECASE,
        ),
        "in",
    ),
    (
        re.compile(
            r"inter\s+(?:al lavoro su|punta|vuole|segue|tratta|offre|chiude per)\s+"
            r"(?P<player>(?-i:[A-Z][A-Za-zÀ-ÿ'\-]*)(?:[ \t]+(?-i:[A-Z][A-Za-zÀ-ÿ'\-]*)){0,2})",
            re.IGNORECASE,
        ),
        "in",
    ),
    (
        re.compile(
            r"inter (?:sign|agree|complete|reach|confirm).{0,40}?for "
            r"(?P<player>(?-i:[A-Z][A-Za-zÀ-ÿ'\-]*)(?:[ \t]+(?-i:[A-Z][A-Za-zÀ-ÿ'\-]*)){0,2})",
            re.IGNORECASE,
        ),
        "in",
    ),
    (
        re.compile(
            r"(?P<player>(?-i:[A-Z][A-Za-zÀ-ÿ'\-]*)(?:[ \t]+(?-i:[A-Z][A-Za-zÀ-ÿ'\-]*)){0,2})\s+"
            r"(?:to|joins|set for|close to|heads to)\s+inter",
            re.IGNORECASE,
        ),
        "in",
    ),
    (
        re.compile(
            r"inter (?:interested in|target|chase|monitor|wants|keen on)\s+"
            r"(?P<player>(?-i:[A-Z][A-Za-zÀ-ÿ'\-]*)(?:[ \t]+(?-i:[A-Z][A-Za-zÀ-ÿ'\-]*)){0,2})",
            re.IGNORECASE,
        ),
        "in",
    ),
    (
        re.compile(
            r"inter (?:make|submit|prepare|launch)\s+(?:bid|offer)\s+for\s+"
            r"(?P<player>(?-i:[A-Z][A-Za-zÀ-ÿ'\-]*)(?:[ \t]+(?-i:[A-Z][A-Za-zÀ-ÿ'\-]*)){0,2})",
            re.IGNORECASE,
        ),
        "in",
    ),
    (
        re.compile(
            r"(?P<player>(?-i:[A-Z][A-Za-zÀ-ÿ'\-]*)(?:[ \t]+(?-i:[A-Z][A-Za-zÀ-ÿ'\-]*)){0,2})\s+"
            r"(?:undergoes|completes|has|passed)"
            r"\s+(?:a )?medical",
            re.IGNORECASE,
        ),
        "in",
    ),
    (
        re.compile(
            r"inter (?:sell|offload|let go)\s+(?P<player>[A-Z][A-Za-z'\- ]{2,40}?)(?=[,.\s]|$)",
            re.IGNORECASE,
        ),
        "out",
    ),
)


def extract_transfer_claims(
    session: Session,
    *,
    club_id: str,
    business_date: str,
    rules: TransferRules,
) -> int:
    """为当日转会类 Story 抽取 Claim 并推进 Case 阶段; 返回新建 Claim 数。"""
    story_ids = list(
        session.scalars(
            select(StoryClassificationRecord.story_id).where(
                StoryClassificationRecord.club_id == club_id,
                StoryClassificationRecord.category == "transfer",
            )
        )
    )
    created = 0
    for story_id in story_ids:
        items = _story_items(session, story_id)
        for item in items:
            text = f"{item.title}\n{item.content or ''}"
            player, direction = _extract_player(text)
            if not player:
                continue
            claim_type = _claim_type(text, rules)
            if claim_type is None:
                continue
            case = _resolve_case(session, club_id=club_id, player=player, direction=direction)
            if story_id not in case.story_ids:
                case.story_ids = [*case.story_ids, story_id]
            raw_hash = _raw_hash(text)
            existing = session.scalar(
                select(TransferClaimRecord).where(
                    TransferClaimRecord.case_id == case.id,
                    TransferClaimRecord.story_id == story_id,
                    TransferClaimRecord.claim_type == claim_type,
                    TransferClaimRecord.raw_hash == raw_hash,
                )
            )
            if existing is not None:
                continue
            origin_reporter = _origin_reporter(session, item.id)
            origin = _find_origin_claim(
                session, case_id=case.id, claim_type=claim_type, reporter=origin_reporter
            )
            claim = TransferClaimRecord(
                case_id=case.id,
                club_id=club_id,
                story_id=story_id,
                claim_type=claim_type,
                player_name=player,
                direction=direction,
                raw_hash=raw_hash,
                publisher=origin_reporter or item.source_id,
                origin_claim_id=origin.id if origin is not None else None,
                is_duplicate=origin is not None,
                raw_text=text[:2000],
                parse_confidence=1.0,
            )
            session.add(claim)
            session.flush()
            session.add(
                TransferClaimEvidenceRecord(
                    claim_id=claim.id,
                    news_item_id=item.id,
                    evidence_type="original_text",
                    value=(item.content or item.summary or item.title)[:4000],
                    url=item.url,
                )
            )
            _advance_case(case, claim_type, rules)
            created += 1
    session.flush()
    return created


def record_outcome(
    session: Session,
    *,
    claim_id: str,
    outcome_type: str,
    operator: str,
    reason: str | None = None,
) -> TransferClaimOutcomeRecord:
    """人工核验 Claim 结果; aborted_external 等外因中止不处罚来源。"""
    claim = session.get(TransferClaimRecord, claim_id)
    if claim is None:
        raise ValueError(f"claim not found: {claim_id}")
    existing = session.scalar(
        select(TransferClaimOutcomeRecord).where(
            TransferClaimOutcomeRecord.claim_id == claim_id,
            TransferClaimOutcomeRecord.source_type == "manual",
        )
    )
    if existing is None:
        existing = TransferClaimOutcomeRecord(
            claim_id=claim_id,
            case_id=claim.case_id,
            outcome_type=outcome_type,
            source_type="manual",
        )
        session.add(existing)
    existing.outcome_type = outcome_type
    existing.evidence = {"reason": reason or "", "operator": operator}
    existing.operator = operator
    if outcome_type in {"aborted_external", "changed_after_report"}:
        case = session.get(TransferCaseRecord, claim.case_id)
        if case is not None and case.status != "closed":
            case.current_stage = (
                "aborted_external" if outcome_type == "aborted_external" else case.current_stage
            )
    if outcome_type in _NEGATIVE_OUTCOMES:
        case = session.get(TransferCaseRecord, claim.case_id)
        if case is not None:
            case.current_stage = "refuted"
    session.flush()
    return existing


def compute_probability(
    session: Session,
    *,
    case_id: str,
    rules: TransferRules,
    evidence_cutoff: datetime | None = None,
) -> TransferProbabilitySnapshotRecord:
    """按阶段/独立来源/冲突/外因中止计算概率区间并追加快照(可回放)。"""
    case = session.get(TransferCaseRecord, case_id)
    if case is None:
        raise ValueError(f"case not found: {case_id}")
    cutoff = evidence_cutoff or datetime.now(UTC)
    claims = list(
        session.scalars(select(TransferClaimRecord).where(TransferClaimRecord.case_id == case.id))
    )
    origins = {claim.publisher for claim in claims if not claim.is_duplicate and claim.publisher}
    outcomes = list(
        session.scalars(
            select(TransferClaimOutcomeRecord).where(TransferClaimOutcomeRecord.case_id == case.id)
        )
    )
    negative_types = {
        outcome.outcome_type for outcome in outcomes if outcome.outcome_type in _PENALTY_OUTCOMES
    }
    has_aborted_external = any(outcome.outcome_type == "aborted_external" for outcome in outcomes)

    cfg = rules.probability
    base = cfg.base_by_stage.get(case.current_stage, 0.1)
    if case.current_stage == "official":
        probability = 1.0
        level = "official"
        origin_boost = 0.0
    else:
        origin_boost = (
            min(max(0, len(origins) - 1), cfg.max_origins_boost) * cfg.independent_origin_boost
        )
        penalty = cfg.conflict_penalty if negative_types else 0.0
        probability = max(0.02, min(0.98, base + origin_boost - penalty))
        level = "high" if probability >= 0.7 else "medium" if probability >= 0.4 else "low"
    margin = 0.0 if level == "official" else cfg.interval_margin
    snapshot = TransferProbabilitySnapshotRecord(
        case_id=case.id,
        club_id=case.club_id,
        probability=round(probability, 4),
        interval_low=round(max(0.0, probability - margin), 4),
        interval_high=round(min(1.0, probability + margin), 4),
        level=level,
        feature_breakdown={
            "stage": case.current_stage,
            "base": base,
            "independent_origins": len(origins),
            "origin_boost": round(origin_boost, 4),
            "conflict_penalty": cfg.conflict_penalty if negative_types else 0.0,
            "negative_outcomes": sorted(negative_types),
            "has_aborted_external": has_aborted_external,
        },
        model_version=cfg.model_version,
        evidence_cutoff=cutoff,
    )
    session.add(snapshot)
    session.flush()
    return snapshot


def list_cases(session: Session, *, club_id: str) -> list[TransferCaseRecord]:
    """列出俱乐部全部转会 Case(按更新时间倒序)。"""
    return list(
        session.scalars(
            select(TransferCaseRecord)
            .where(TransferCaseRecord.club_id == club_id)
            .order_by(TransferCaseRecord.updated_at.desc())
        )
    )


def _story_items(session: Session, story_id: str) -> list[NewsItemRecord]:
    member_ids = [
        row.news_item_id
        for row in session.scalars(
            select(StoryMemberRecord).where(StoryMemberRecord.story_id == story_id)
        )
    ]
    if not member_ids:
        return []
    return list(session.scalars(select(NewsItemRecord).where(NewsItemRecord.id.in_(member_ids))))


def _extract_player(text: str) -> tuple[str | None, str]:
    for pattern, direction in _PLAYER_PATTERNS:
        match = pattern.search(text)
        if match:
            player = re.sub(r"\s+", " ", match.group("player")).strip().strip(",. ")
            return player, direction
    return None, "in"


def _claim_type(text: str, rules: TransferRules) -> str | None:
    lowered = text.lower()
    # 终态类型优先(倒序扫描 YAML 顺序: negative/official/signed/...)
    for claim_type in reversed(list(rules.claim_keywords)):
        for keyword in rules.claim_keywords[claim_type]:
            if re.search(r"\b" + re.escape(keyword.lower()), lowered):
                return claim_type
    return None


def _raw_hash(text: str) -> str:
    normalized = re.sub(r"\s+", " ", text).strip().lower()
    return hashlib.sha256(normalized.encode("utf-8")).hexdigest()


def _resolve_case(
    session: Session, *, club_id: str, player: str, direction: str
) -> TransferCaseRecord:
    case = session.scalar(
        select(TransferCaseRecord).where(
            TransferCaseRecord.club_id == club_id,
            TransferCaseRecord.player_name == player,
            TransferCaseRecord.direction == direction,
        )
    )
    if case is None:
        case = TransferCaseRecord(
            club_id=club_id,
            player_name=player,
            direction=direction,
            current_stage="rumor",
        )
        session.add(case)
        session.flush()
    return case


def _origin_reporter(session: Session, news_item_id: str) -> str | None:
    return session.scalar(
        select(ProvenanceEdgeRecord.reporter_id).where(
            ProvenanceEdgeRecord.news_item_id == news_item_id,
            ProvenanceEdgeRecord.relation == "origin",
            ProvenanceEdgeRecord.reporter_id.is_not(None),
        )
    )


def _find_origin_claim(
    session: Session,
    *,
    case_id: str,
    claim_type: str,
    reporter: str | None,
) -> TransferClaimRecord | None:
    if reporter is None:
        return None
    return session.scalar(
        select(TransferClaimRecord).where(
            TransferClaimRecord.case_id == case_id,
            TransferClaimRecord.claim_type == claim_type,
            TransferClaimRecord.publisher == reporter,
            TransferClaimRecord.is_duplicate.is_(False),
        )
    )


def _advance_case(case: TransferCaseRecord, claim_type: str, rules: TransferRules) -> None:
    stage = rules.stage_by_claim.get(claim_type)
    if stage is None:
        return
    if stage in _TERMINAL_STAGES:
        case.current_stage = stage
        if stage in {"refuted", "aborted", "aborted_external"}:
            case.status = "closed"
        return
    if stage in _STAGE_ORDER:
        current_index = (
            _STAGE_ORDER.index(case.current_stage) if case.current_stage in _STAGE_ORDER else -1
        )
        new_index = _STAGE_ORDER.index(stage)
        if new_index > current_index:
            case.current_stage = stage
            if stage == "official":
                case.status = "closed"
