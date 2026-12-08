"""复用持久化操作队列, 为同一冻结稿安排有限次数的延迟补推。"""

from __future__ import annotations

from datetime import timedelta
from pathlib import Path
from typing import Any

import httpx
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from club_news.config.models import WechatConfig
from club_news.pipeline.snapshot import snapshot_content_hash
from club_news.storage.models import (
    AuditEventRecord,
    OperationEventRecord,
    OperationRequestRecord,
    utcnow,
)
from club_news.wechat.client import WechatApiError
from club_news.wechat.delivery import DeliveryPending
from club_news.wechat.review import DraftReviewBlocked


def retryable_failure(error: Exception) -> bool:
    if isinstance(error, DraftReviewBlocked):
        return bool(error.report["status"] == "failed" and error.report.get("retryable", False))
    if isinstance(error, (DeliveryPending, httpx.HTTPError)):
        return True
    if isinstance(error, WechatApiError):
        status = error.payload.get("status_code")
        return (
            error.errcode is None and (status is None or status == 429 or status >= 500)
        ) or error.errcode in (-1, 40001, 42001, 45011)
    return "没有可用的封面图片" in str(error)


def recovery_event(
    session: Session, operation: OperationRequestRecord, kind: str, message: str
) -> None:
    sequence = (
        session.scalar(
            select(func.max(OperationEventRecord.sequence)).where(
                OperationEventRecord.operation_request_id == operation.id
            )
        )
        or 0
    )
    session.add(
        OperationEventRecord(
            operation_request_id=operation.id,
            sequence=sequence + 1,
            event_type=kind,
            message=message,
            payload=operation.result,
        )
    )


def schedule_recovery(
    session: Session,
    *,
    edition_id: str,
    club_id: str,
    business_date: str,
    config: WechatConfig,
    config_root: Path,
    outputs_root: Path,
    binding: dict[str, str],
    issue_no: str | None,
    cover_image_url: str | None,
    error: Exception | None,
    active_timeout_seconds: int = 3600,
) -> None:
    if not config.recovery_enabled:
        return
    key = "wechat-recovery:" + snapshot_content_hash({"edition_id": edition_id, **binding})
    row = session.scalar(
        select(OperationRequestRecord).where(OperationRequestRecord.idempotency_key == key)
    )
    if error is None and row is not None:
        return
    if row is None:
        row = OperationRequestRecord(
            operation_id="wechat.push",
            club_id=club_id,
            business_date=business_date,
            actor="wechat-recovery",
            reason="自动恢复冻结稿的审稿和草稿投递",
            idempotency_key=key,
            config_hash=binding["config_hash"],
            parameters={
                "edition_id": edition_id,
                "issue_no": issue_no,
                "cover_image_url": cover_image_url,
            },
            result={
                "recovery": {
                    **binding,
                    "attempts": 0,
                    "delays": config.recovery_delays_seconds,
                    "config_root": str(config_root.resolve()),
                    "outputs_root": str(outputs_root.resolve()),
                }
            },
        )
        session.add(row)
        session.flush()
    meta = dict(row.result["recovery"])
    if error is None:
        meta.update(
            next_at=(utcnow() + timedelta(seconds=active_timeout_seconds)).isoformat(),
            needs_attention=False,
            in_progress=True,
        )
        row.status = "queued"
        row.result = {**row.result, "recovery": meta}
        recovery_event(session, row, "delivery_started", "原任务正在处理, 已登记中断恢复保护")
        session.commit()
        return
    attempts = meta["attempts"]
    delays = meta["delays"]
    retry = retryable_failure(error) and attempts < len(delays)
    meta["next_at"] = (
        (utcnow() + timedelta(seconds=delays[attempts])).isoformat() if retry else None
    )
    meta["needs_attention"] = not retry
    meta["last_error"] = str(error)
    meta["in_progress"] = False
    row.result = {**row.result, "recovery": meta}
    row.error_message = str(error)
    row.status = "queued" if retry else "failed"
    row.finished_at = None if retry else utcnow()
    message = (
        f"将在 {meta['next_at']} 从保存稿自动补推 ({attempts}/{len(delays)})"
        if retry
        else "自动恢复已停止, 请查看故障原因"
    )
    recovery_event(session, row, "retry_scheduled" if retry else "attention_required", message)
    session.add(
        AuditEventRecord(
            actor="wechat-recovery",
            action="wechat.recovery",
            target_type="operation",
            target_id=row.id,
            result=row.status,
            after={
                "edition_id": edition_id,
                "attempts": attempts,
                "next_at": meta["next_at"],
                "needs_attention": not retry,
                "error": str(error),
            },
        )
    )
    session.commit()


def complete_recovery(
    session: Session, edition_id: str, result: dict[str, Any], binding: dict[str, str]
) -> None:
    rows = session.scalars(
        select(OperationRequestRecord).where(
            OperationRequestRecord.actor == "wechat-recovery",
            OperationRequestRecord.status.in_(("queued", "running", "failed")),
        )
    )
    for row in rows:
        if row.parameters.get("edition_id") != edition_id:
            continue
        if any(
            row.result.get("recovery", {}).get(key) != binding[key]
            for key in ("account", "edition_hash")
        ):
            continue
        row.status = "success"
        row.finished_at = utcnow()
        row.error_message = None
        row.result = {
            **row.result,
            **result,
            "recovery": {
                **row.result["recovery"],
                "next_at": None,
                "needs_attention": False,
                "in_progress": False,
            },
        }
        recovery_event(session, row, "delivered", "微信草稿已回读验收, 自动补推任务完成")
    session.commit()
