"""Phase 15: 抓取健康度快照(成功率/延迟/连续失败/新鲜度), 与内容可靠度分离。"""

from __future__ import annotations

from datetime import UTC, datetime, timedelta

from sqlalchemy import select
from sqlalchemy.orm import Session

from club_news.storage.models import SourceHealthSnapshotRecord, SourceRun


def snapshot_source_health(
    session: Session,
    *,
    club_id: str,
    window_hours: int = 24,
    now: datetime | None = None,
) -> int:
    """基于 source_runs 生成各信源健康度快照(追加写)。"""
    now = now or datetime.now(UTC)
    window_start = now - timedelta(hours=window_hours)
    runs = list(
        session.scalars(
            select(SourceRun).where(
                SourceRun.club_id == club_id,
                SourceRun.created_at >= window_start,
            )
        )
    )
    by_source: dict[str, list[SourceRun]] = {}
    for run in runs:
        by_source.setdefault(run.source_id, []).append(run)
    created = 0
    for source_id, source_runs in by_source.items():
        ordered = sorted(source_runs, key=lambda r: r.created_at)
        successes = [r for r in ordered if r.status == "success"]
        failures = [r for r in ordered if r.status != "success"]
        total = len(ordered)
        latency: list[float] = []
        for run in ordered:
            if run.started_at and run.finished_at:
                latency.append((run.finished_at - run.started_at).total_seconds() * 1000)
        consecutive = 0
        for run in reversed(ordered):
            if run.status == "success":
                break
            consecutive += 1
        freshness = None
        if successes:
            freshness = max(0.0, (now - successes[-1].created_at).total_seconds() / 3600.0)
        fail_rate = len(failures) / total if total else 0.0
        status = "healthy" if fail_rate == 0.0 else "degraded" if fail_rate < 0.5 else "down"
        session.add(
            SourceHealthSnapshotRecord(
                club_id=club_id,
                source_id=source_id,
                window_start=window_start,
                window_end=now,
                success_count=len(successes),
                fail_count=len(failures),
                avg_latency_ms=round(sum(latency) / len(latency), 1) if latency else None,
                parse_success_rate=round(len(successes) / total, 4) if total else None,
                consecutive_failures=consecutive,
                freshness_hours=round(freshness, 2) if freshness is not None else None,
                status=status,
            )
        )
        created += 1
    session.flush()
    return created


def latest_health(session: Session, *, club_id: str) -> list[SourceHealthSnapshotRecord]:
    """每个信源取最新一条健康度。"""
    rows: list[SourceHealthSnapshotRecord] = []
    seen: set[str] = set()
    for row in session.scalars(
        select(SourceHealthSnapshotRecord)
        .where(SourceHealthSnapshotRecord.club_id == club_id)
        .order_by(SourceHealthSnapshotRecord.created_at.desc())
    ):
        if row.source_id in seen:
            continue
        seen.add(row.source_id)
        rows.append(row)
    return rows
