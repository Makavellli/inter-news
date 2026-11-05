# 中文业务说明: 数据库锁, 防止同一任务重复触发。

"""Simple database-backed job lock with heartbeat and expiry."""

from __future__ import annotations

from datetime import timedelta

from sqlalchemy import select
from sqlalchemy.orm import Session

from club_news.storage.models import JobLockRecord, utcnow


def acquire_lock(
    session: Session,
    *,
    lock_key: str,
    run_id: str,
    ttl_seconds: int = 3600,
) -> bool:
    """Try to acquire ``lock_key``; expired locks are stolen."""
    now = utcnow()
    existing = session.scalar(select(JobLockRecord).where(JobLockRecord.lock_key == lock_key))
    if existing is not None:
        if existing.expires_at > now:
            return False
        existing.run_id = run_id
        existing.locked_at = now
        existing.heartbeat_at = now
        existing.expires_at = now + timedelta(seconds=ttl_seconds)
        session.flush()
        return True
    session.add(
        JobLockRecord(
            lock_key=lock_key,
            run_id=run_id,
            locked_at=now,
            heartbeat_at=now,
            expires_at=now + timedelta(seconds=ttl_seconds),
        )
    )
    session.flush()
    return True


def heartbeat_lock(session: Session, *, lock_key: str, ttl_seconds: int = 3600) -> bool:
    now = utcnow()
    lock = session.scalar(select(JobLockRecord).where(JobLockRecord.lock_key == lock_key))
    if lock is None or lock.expires_at <= now:
        return False
    lock.heartbeat_at = now
    lock.expires_at = now + timedelta(seconds=ttl_seconds)
    session.flush()
    return True


def release_lock(session: Session, *, lock_key: str, run_id: str | None = None) -> bool:
    lock = session.scalar(select(JobLockRecord).where(JobLockRecord.lock_key == lock_key))
    if lock is None or (run_id is not None and lock.run_id != run_id):
        return False
    session.delete(lock)
    session.flush()
    return True
