# 中文业务说明: 影子运行人工评测指标与记录。

"""Shadow-run evaluation: metrics computation and persistence."""

from __future__ import annotations

from dataclasses import dataclass

from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from club_news.storage.models import QualityEvaluationRecord


@dataclass(frozen=True)
class EvaluationInputs:
    gold_count: int
    captured_count: int
    overlaps: int
    duplicate_story_count: int
    fact_errors: int
    serious_errors: int
    note: str | None = None


def compute_metrics(inputs: EvaluationInputs) -> dict[str, float]:
    recall = inputs.overlaps / inputs.gold_count if inputs.gold_count else 0.0
    precision = inputs.overlaps / inputs.captured_count if inputs.captured_count else 0.0
    duplicate_rate = (
        inputs.duplicate_story_count / inputs.captured_count if inputs.captured_count else 0.0
    )
    fact_error_rate = inputs.fact_errors / inputs.captured_count if inputs.captured_count else 0.0
    return {
        "recall": round(recall, 4),
        "precision": round(precision, 4),
        "duplicate_rate": round(duplicate_rate, 4),
        "fact_error_rate": round(fact_error_rate, 4),
    }


def save_evaluation(
    session: Session,
    *,
    club_id: str,
    report_date: str,
    inputs: EvaluationInputs,
    metrics: dict[str, float],
) -> QualityEvaluationRecord:
    session.execute(
        delete(QualityEvaluationRecord).where(
            QualityEvaluationRecord.club_id == club_id,
            QualityEvaluationRecord.report_date == report_date,
        )
    )
    record = QualityEvaluationRecord(
        club_id=club_id,
        report_date=report_date,
        gold_count=inputs.gold_count,
        captured_count=inputs.captured_count,
        overlaps=inputs.overlaps,
        duplicate_story_count=inputs.duplicate_story_count,
        fact_errors=inputs.fact_errors,
        serious_errors=inputs.serious_errors,
        recall=metrics["recall"],
        precision=metrics["precision"],
        duplicate_rate=metrics["duplicate_rate"],
        fact_error_rate=metrics["fact_error_rate"],
        note=inputs.note,
    )
    session.add(record)
    session.flush()
    return record


def latest_evaluation(
    session: Session,
    *,
    club_id: str,
) -> QualityEvaluationRecord | None:
    return session.scalar(
        select(QualityEvaluationRecord)
        .where(QualityEvaluationRecord.club_id == club_id)
        .order_by(QualityEvaluationRecord.created_at.desc())
        .limit(1)
    )
