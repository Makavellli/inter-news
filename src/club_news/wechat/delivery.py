"""草稿投递清单、远端内容验收及断连对账, 不执行正式发布。"""

from __future__ import annotations

import json
import re
import tempfile
from datetime import datetime
from html.parser import HTMLParser
from pathlib import Path
from typing import Any
from urllib.parse import urlsplit, urlunsplit

from sqlalchemy.orm import Session

from club_news.pipeline.snapshot import snapshot_content_hash
from club_news.storage.models import AuditEventRecord, PublicationRecord, utcnow
from club_news.wechat.client import WechatApiError, WechatClient


class DeliveryPending(RuntimeError):
    """尚需等待可核对的远端结果, 允许延迟重试。"""


class DeliveryMismatch(RuntimeError):
    """远端内容或身份有歧义, 不可自动创建另一份草稿。"""


class _Markup(HTMLParser):
    def __init__(self, markup: str) -> None:
        super().__init__(convert_charrefs=True)
        self.parts: list[str] = []
        self.image_count = 0
        self.feed(markup)

    def handle_data(self, data: str) -> None:
        self.parts.append(re.sub(r"\s+", "", data))

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        if tag != "img":
            return
        attributes = dict(attrs)
        source = attributes.get("src") or attributes.get("data-src") or ""
        parts = urlsplit(source)
        if (parts.hostname or "").endswith(".qpic.cn"):
            source = urlunsplit(("https", parts.netloc, re.sub(r"/\d+$", "", parts.path), "", ""))
        self.image_count += 1
        self.parts.append(f"<IMG:{source}>")


def article_signature(article: dict[str, Any]) -> dict[str, Any]:
    parsed = _Markup(str(article.get("content") or ""))
    return {
        "title": article.get("title"),
        "digest": article.get("digest"),
        "markup_hash": snapshot_content_hash({"text_and_images": "".join(parsed.parts)}),
        "image_count": parsed.image_count,
    }


def save_manifest(output_dir: Path, edition_id: str, article: dict[str, Any]) -> dict[str, Any]:
    state: dict[str, Any] = {
        "edition_id": edition_id,
        "article": article,
        "signature": article_signature(article),
    }
    checksum = snapshot_content_hash(state)
    path = output_dir / f"{edition_id}.{checksum[:16]}.delivery.json"
    if not path.exists():
        with tempfile.NamedTemporaryFile(
            mode="w", encoding="utf-8", dir=output_dir, delete=False
        ) as stream:
            json.dump(state, stream, ensure_ascii=False, indent=2)
            temp_path = Path(stream.name)
        temp_path.replace(path)
    return {
        "manifest_path": str(path.resolve()),
        "manifest_hash": checksum,
        "submitted_at": utcnow().isoformat(),
    }


def load_manifest(record: PublicationRecord, output_dir: Path) -> dict[str, Any]:
    delivery = record.payload.get("delivery") or {}
    path = Path(delivery.get("manifest_path", "")).resolve()
    if path.parent != output_dir.resolve():
        raise DeliveryMismatch("投递清单缺失或路径不合法, 请核对旧回执")
    try:
        state: dict[str, Any] = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        raise DeliveryMismatch("投递清单无法读取, 拒绝重复创建") from None
    if (
        snapshot_content_hash(state) != delivery.get("manifest_hash")
        or state.get("edition_id") != record.edition_id
    ):
        raise DeliveryMismatch("投递清单校验失败, 拒绝重复创建")
    return state


def verify_receipt(
    session: Session, record: PublicationRecord, client: WechatClient, output_dir: Path
) -> None:
    state = load_manifest(record, output_dir)
    assert record.external_id
    record.status = "verifying"
    session.commit()
    try:
        remote = client.get_draft(record.external_id)
    except WechatApiError as exc:
        verification = {
            "verified_at": utcnow().isoformat(),
            "expected": state["signature"],
            "actual": None,
            "passed": False,
            "error": str(exc),
        }
        record.payload = {**record.payload, "delivery_verification": verification}
        record.status = "verify_failed" if exc.errcode == 40007 else "verifying"
        record.last_error = str(exc)
        session.add(
            AuditEventRecord(
                actor="wechat-delivery",
                action="wechat.verify",
                target_type="publication",
                target_id=record.id,
                after=verification,
                result="failed",
            )
        )
        session.commit()
        if exc.errcode == 40007:
            raise DeliveryMismatch(
                "微信回执已失效或远端草稿已不存在, 保留原 ID 并提示处理, 不会盲目重建"
            ) from None
        raise
    articles = remote.get("news_item") or []
    actual = article_signature(articles[0]) if len(articles) == 1 else None
    verification = {
        "verified_at": utcnow().isoformat(),
        "expected": state["signature"],
        "actual": actual,
        "passed": actual == state["signature"],
    }
    record.payload = {**record.payload, "delivery_verification": verification}
    record.status = "pushed" if verification["passed"] else "verify_failed"
    record.last_error = None if verification["passed"] else "微信草稿回读与投递清单不一致"
    session.add(
        AuditEventRecord(
            actor="wechat-delivery",
            action="wechat.verify",
            target_type="publication",
            target_id=record.id,
            after=verification,
            result="success" if verification["passed"] else "failed",
        )
    )
    session.commit()
    if not verification["passed"]:
        raise DeliveryMismatch("微信草稿回读与投递清单不一致, 已保留远端 ID, 不会重复建稿")


def reconcile_uncertain(
    session: Session,
    record: PublicationRecord,
    client: WechatClient,
    output_dir: Path,
    grace_seconds: int,
) -> bool:
    """返回 True 表示找到并验收草稿; 两次完整查询均缺失后才允许重新上传。"""
    state = load_manifest(record, output_dir)
    matches: list[str] = []
    ambiguous: list[str] = []
    offset = 0
    total: int | None = None
    seen: set[str] = set()
    while True:
        page = client.list_drafts(offset=offset, count=20, no_content=0)
        current_total = page.get("total_count")
        if (
            not isinstance(current_total, int)
            or current_total < 0
            or (total is not None and total != current_total)
        ):
            raise DeliveryPending("微信草稿列表在对账中发生变化, 稍后重新完整查询")
        total = current_total
        items = page.get("item") or []
        for item in items:
            media_id = item.get("media_id")
            if not isinstance(media_id, str) or media_id in seen:
                raise DeliveryPending("微信草稿分页返回重复或无效 ID, 未确认缺失")
            seen.add(media_id)
            articles = (item.get("content") or {}).get("news_item") or []
            if len(articles) == 1 and article_signature(articles[0]) == state["signature"]:
                matches.append(media_id)
            elif len(articles) == 1 and all(
                articles[0].get(key) == state["signature"][key] for key in ("title", "digest")
            ):
                ambiguous.append(media_id)
        offset += len(items)
        if offset == total:
            break
        if not items or offset > total:
            raise DeliveryPending("微信草稿列表未完整返回, 未确认缺失")
    if len(matches) > 1:
        raise DeliveryMismatch("远端存在多个匹配草稿, 已保留对账状态, 不会再次创建")
    if not matches and ambiguous:
        raise DeliveryMismatch("远端存在同标题摘要但正文或图片不同的草稿, 不会盲目重复创建")
    session.add(
        AuditEventRecord(
            actor="wechat-delivery",
            action="wechat.reconcile",
            target_type="publication",
            target_id=record.id,
            after={"total": total, "matches": matches},
        )
    )
    if matches:
        record.external_id = matches[0]
        record.status = "verifying"
        session.commit()
        verify_receipt(session, record, client, output_dir)
        return True
    delivery = dict(record.payload["delivery"])
    first_absence = delivery.get("first_absence_at")
    if first_absence is None:
        delivery["first_absence_at"] = utcnow().isoformat()
        record.payload = {**record.payload, "delivery": delivery}
        session.commit()
        raise DeliveryPending("首次完整对账未发现草稿, 等待后再次确认, 暂不重复创建")
    if (utcnow() - datetime.fromisoformat(first_absence)).total_seconds() < grace_seconds:
        session.commit()
        raise DeliveryPending("等待第二次远端缺失确认")
    record.status = "failed"
    record.last_error = "两次完整查询均未发现草稿, 允许恢复上传"
    session.commit()
    return False
