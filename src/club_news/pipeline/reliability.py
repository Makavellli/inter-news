"""Phase 15: Reporter/Organization 可靠度 Beta 更新与可追溯快照。"""

from __future__ import annotations

import math
from datetime import UTC, datetime, timedelta
from statistics import NormalDist

from sqlalchemy import select
from sqlalchemy.orm import Session

from club_news.config.models import ReliabilityRules
from club_news.storage.models import (
    ReliabilitySnapshotRecord,
    TransferClaimOutcomeRecord,
    TransferClaimRecord,
)

TOPIC = "transfer"


def compute_reliability_snapshots(
    session: Session,
    *,
    club_id: str,
    rules: ReliabilityRules,
    now: datetime | None = None,
) -> int:
    """按 (subject, topic, claim_type, window) 计算可靠度快照(追加写)。"""
    now = now or datetime.now(UTC)
    claims_by_id = {
        claim.id: claim
        for claim in session.scalars(
            select(TransferClaimRecord).where(TransferClaimRecord.club_id == club_id)
        )
    }
    outcomes = list(
        session.scalars(
            select(TransferClaimOutcomeRecord).where(
                TransferClaimOutcomeRecord.case_id.in_(
                    select(TransferClaimRecord.case_id).where(
                        TransferClaimRecord.club_id == club_id
                    )
                )
            )
        )
    )
    created = 0
    for window_days in rules.evaluation_windows_days:
        window_start = now - timedelta(days=window_days)
        window_outcomes = [
            outcome for outcome in outcomes if window_start <= outcome.created_at <= now
        ]
        grouped: dict[tuple[str, str, str], list[TransferClaimOutcomeRecord]] = {}
        for outcome in window_outcomes:
            claim = claims_by_id.get(outcome.claim_id)
            if claim is None:
                continue
            subject_type, subject_id = _subject(claim)
            key = (subject_type, subject_id, claim.claim_type)
            grouped.setdefault(key, []).append(outcome)

        for (subject_type, subject_id, claim_type), key_outcomes in grouped.items():
            snapshot = _snapshot_for_key(
                session,
                club_id=club_id,
                subject_type=subject_type,
                subject_id=subject_id,
                topic=TOPIC,
                claim_type=claim_type,
                window_start=window_start,
                window_end=now,
                outcomes=key_outcomes,
                rules=rules,
            )
            if snapshot is not None:
                session.add(snapshot)
                created += 1
    session.flush()
    return created


def _subject(claim: TransferClaimRecord) -> tuple[str, str]:
    """reporter 或 organization: 以 publisher 是否形如 reporter 字典 id 判断。"""
    publisher = claim.publisher or claim.club_id
    if "_" in publisher and publisher.islower():
        return "reporter", publisher
    return "organization", publisher


def _snapshot_for_key(
    session: Session,
    *,
    club_id: str,
    subject_type: str,
    subject_id: str,
    topic: str,
    claim_type: str,
    window_start: datetime,
    window_end: datetime,
    outcomes: list[TransferClaimOutcomeRecord],
    rules: ReliabilityRules,
) -> ReliabilitySnapshotRecord | None:
    weights = rules.outcome_weights
    weighted = [
        (outcome, weights.get(outcome.outcome_type))
        for outcome in outcomes
        if weights.get(outcome.outcome_type) is not None
    ]
    sample_size = len(outcomes)
    effective = len(weighted)
    alpha = rules.default_prior_alpha + sum(float(w) for _o, w in weighted if w is not None)
    beta = rules.default_prior_beta + sum(1.0 - float(w) for _o, w in weighted if w is not None)
    evidence_refs = [outcome.id for outcome in outcomes]

    if effective < rules.min_effective_samples:
        return ReliabilitySnapshotRecord(
            club_id=club_id,
            subject_type=subject_type,
            subject_id=subject_id,
            topic=topic,
            claim_type=claim_type,
            window_start=window_start,
            window_end=window_end,
            prior_alpha=rules.default_prior_alpha,
            prior_beta=rules.default_prior_beta,
            sample_size=sample_size,
            effective_samples=effective,
            estimate=None,
            interval_low=None,
            interval_high=None,
            drift=None,
            level="insufficient",
            model_version=rules.model_version,
            evidence_refs=evidence_refs,
        )

    estimate = alpha / (alpha + beta)
    low, high = _wilson_interval(estimate, effective, rules.interval_confidence)
    previous = _previous_estimate(
        session,
        subject_type=subject_type,
        subject_id=subject_id,
        topic=topic,
        claim_type=claim_type,
        before=window_end,
    )
    drift = round(estimate - previous, 4) if previous is not None else None
    level = "high" if estimate >= 0.7 else "medium" if estimate >= 0.4 else "low"
    return ReliabilitySnapshotRecord(
        club_id=club_id,
        subject_type=subject_type,
        subject_id=subject_id,
        topic=topic,
        claim_type=claim_type,
        window_start=window_start,
        window_end=window_end,
        prior_alpha=rules.default_prior_alpha,
        prior_beta=rules.default_prior_beta,
        sample_size=sample_size,
        effective_samples=effective,
        estimate=round(estimate, 4),
        interval_low=round(low, 4),
        interval_high=round(high, 4),
        drift=drift,
        level=level,
        model_version=rules.model_version,
        evidence_refs=evidence_refs,
    )


def _previous_estimate(
    session: Session,
    *,
    subject_type: str,
    subject_id: str,
    topic: str,
    claim_type: str,
    before: datetime,
) -> float | None:
    row = session.scalar(
        select(ReliabilitySnapshotRecord)
        .where(
            ReliabilitySnapshotRecord.subject_type == subject_type,
            ReliabilitySnapshotRecord.subject_id == subject_id,
            ReliabilitySnapshotRecord.topic == topic,
            ReliabilitySnapshotRecord.claim_type == claim_type,
            ReliabilitySnapshotRecord.created_at < before,
            ReliabilitySnapshotRecord.estimate.is_not(None),
        )
        .order_by(ReliabilitySnapshotRecord.created_at.desc())
        .limit(1)
    )
    return row.estimate if row is not None else None


def _wilson_interval(estimate: float, n: int, confidence: float) -> tuple[float, float]:
    """Wilson 区间: 小样本下比正态近似更稳, 无需 scipy。"""
    z = NormalDist().inv_cdf((1.0 + confidence) / 2.0)
    z2 = z * z
    denom = 1.0 + z2 / n
    center = (estimate + z2 / (2.0 * n)) / denom
    margin = z * math.sqrt(estimate * (1.0 - estimate) / n + z2 / (4.0 * n * n)) / denom
    return max(0.0, center - margin), min(1.0, center + margin)


def latest_reliability(
    session: Session,
    *,
    club_id: str,
    window_days: int = 30,
) -> list[ReliabilitySnapshotRecord]:
    """按 (subject, topic, claim_type) 取指定窗口最新快照。"""
    rows: list[ReliabilitySnapshotRecord] = []
    seen: set[tuple[str, str, str, str]] = set()
    for row in session.scalars(
        select(ReliabilitySnapshotRecord)
        .where(ReliabilitySnapshotRecord.club_id == club_id)
        .order_by(
            ReliabilitySnapshotRecord.created_at.desc(),
            ReliabilitySnapshotRecord.window_end.desc(),
        )
    ):
        key = (row.subject_type, row.subject_id, row.topic, row.claim_type)
        if key in seen:
            continue
        if row.window_end < datetime.now(UTC) - timedelta(days=window_days):
            continue
        seen.add(key)
        rows.append(row)
    return rows
