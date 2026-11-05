"""EditionSpec -> 微信公众号草稿的编排与发布。"""

from __future__ import annotations

import hashlib
import html
import json
import time
from datetime import datetime
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo

import httpx
from sqlalchemy import select
from sqlalchemy.orm import Session

from club_news.config.models import WechatCardPolicy, WechatConfig, WechatTypography
from club_news.pipeline.compose import load_edition_spec
from club_news.storage.models import NewsItemRecord, PublicationRecord, StoryMemberRecord
from club_news.wechat.assets import (
    embed_preview_assets,
    load_template_assets,
    upload_template_assets,
)
from club_news.wechat.card import build_card_metadata
from club_news.wechat.client import WechatApiError, WechatClient
from club_news.wechat.renderer import render_body_html, render_wechat_draft_html
from club_news.wechat.sanitize import sanitize_wechat_html


def build_draft_article(
    spec: dict[str, Any],
    *,
    issue_title: str,
    issue_date: str,
    issue_no: str,
    issue_intro: str,
    template_text: str,
    article_images: dict[str, str],
    article_meta: dict[str, dict[str, str]],
    typography: WechatTypography | None = None,
    card_policy: WechatCardPolicy | None = None,
    draft_title_prefix: str = "",
    digest_fallback: str | None = None,
) -> tuple[dict[str, Any], str]:
    """构建单篇草稿 article 参数与渲染后的 HTML。"""
    issue_points: list[str] = []
    articles: list[dict[str, str]] = []
    index = 0
    typography = typography or WechatTypography()
    for module in spec.get("modules", []):
        items = module.get("items") or []
        if not items:
            continue
        issue_points.append(str(module.get("title") or module.get("module_type") or ""))
        priority_tier = str(module.get("priority_tier") or "P3")
        prominent = priority_tier in ("headline", "main", "P0", "P1")
        title_size = format(
            typography.headline_title_size if prominent else typography.article_title_size, "g"
        )
        body_size = typography.headline_body_size if prominent else typography.article_body_size
        for item in items:
            index += 1
            story_id = str(item.get("story_id") or "")
            meta = article_meta.get(story_id, {})
            source = _first_source(item)
            media = (module.get("render_hints", {}).get("body_media") or {}).get(story_id, [])
            articles.append(
                {
                    "index": f"{index:02d}",
                    "category": str(module.get("title") or module.get("module_type") or "新闻"),
                    "title": str(item.get("title") or ""),
                    "title_size": title_size,
                    "meta_formatted": meta.get("meta_formatted", ""),
                    "image_url": "" if media else article_images.get(story_id, ""),
                    "body_html": render_body_html(
                        item.get("body"), font_size=body_size, media=media
                    ),
                    "source_url": source.get("url", ""),
                    "source_name": source.get("source_name", ""),
                }
            )
    html_text = render_wechat_draft_html(
        template_text,
        issue_title=issue_title,
        issue_date=issue_date,
        issue_no=issue_no,
        issue_intro=issue_intro,
        issue_points=issue_points,
        articles=articles,
    )
    metadata = build_card_metadata(
        spec,
        brand=issue_title,
        issue_date=issue_date,
        fallback=digest_fallback or issue_intro,
        policy=card_policy or WechatCardPolicy(),
        title_prefix=draft_title_prefix,
    )
    return (
        {
            **metadata,
            "content": html_text,
        },
        html_text,
    )


def push_edition_draft(
    session: Session,
    *,
    edition_id: str,
    config: WechatConfig,
    config_root: Path,
    outputs_root: Path,
    client: WechatClient | None = None,
    issue_no: str | None = None,
    cover_image_url: str | None = None,
    preview: bool = False,
) -> dict[str, Any]:
    """把指定 Edition 渲染为公众号草稿并推送到草稿箱。"""
    spec = load_edition_spec(session, edition_id)
    gallery_urls = {
        image["url"]
        for module in spec.get("modules", [])
        for images in (module.get("render_hints", {}).get("body_media") or {}).values()
        for image in images
    }
    business_date = str(spec["business_date"])
    issue_date = datetime.strptime(business_date, "%Y-%m-%d").strftime("%Y.%m.%d")
    resolved_issue_no = issue_no or config.issue_no

    template_path = Path(config.template_path)
    if not template_path.is_absolute():
        template_path = config_root.parent / template_path
    if not template_path.is_file():
        raise FileNotFoundError(f"公众号模板不存在: {template_path}")
    template_text = template_path.read_text(encoding="utf-8")

    article_images: dict[str, str] = {}
    article_meta: dict[str, dict[str, str]] = {}
    cover_candidates: list[str] = []
    if cover_image_url:
        cover_candidates.append(cover_image_url)
    if config.cover_image_url:
        cover_candidates.append(config.cover_image_url)
    for module in spec.get("modules", []):
        for item in module.get("items") or []:
            story_id = str(item.get("story_id") or "")
            if not story_id:
                continue
            enriched = _enrich_story(session, story_id, str(module.get("title") or "新闻"))
            article_images[story_id] = enriched["image_url"]
            article_meta[story_id] = {
                "meta_formatted": enriched["meta_formatted"],
                "image_url": enriched["image_url"],
            }
            if enriched["image_url"]:
                cover_candidates.append(enriched["image_url"])

    article, html_text = build_draft_article(
        spec,
        issue_title=config.issue_title,
        issue_date=issue_date,
        issue_no=resolved_issue_no,
        issue_intro=config.issue_intro,
        template_text=template_text,
        article_images=article_images,
        article_meta=article_meta,
        typography=config.typography,
        card_policy=config.card,
        draft_title_prefix=config.draft_title_prefix,
        digest_fallback=config.defaults.digest,
    )
    _apply_defaults(article, config)
    assets = load_template_assets(html_text, template_path)
    # API 与人工安全预览使用同一 CSS 子集, 不把浏览器专用样式交给微信隐式裁剪。
    article["content"] = sanitize_wechat_html(html_text)
    # 指纹包含正文与全部发布选项, 上传返回的随机 media_id 不参与。
    content_hash = hashlib.sha256(
        json.dumps(
            {
                "article": article,
                "covers": cover_candidates,
                "inline": config.upload_inline_images,
                **(
                    {"template_assets": {asset.reference: asset.content_hash for asset in assets}}
                    if assets
                    else {}
                ),
            },
            ensure_ascii=False,
            sort_keys=True,
        ).encode("utf-8")
    ).hexdigest()
    output_dir = outputs_root / business_date / str(spec["club_id"]) / "wechat"
    output_dir.mkdir(parents=True, exist_ok=True)
    preview_path = output_dir / f"{edition_id}.html"
    preview_path.write_text(embed_preview_assets(html_text, assets), encoding="utf-8")
    # 微信安全版: 供人工复制粘贴, 去掉渐变/阴影/flex 等微信易丢样式
    safe_path = output_dir / f"{edition_id}.wechat-safe.html"
    safe_path.write_text(embed_preview_assets(article["content"], assets), encoding="utf-8")

    if preview:
        return {
            "edition_id": edition_id,
            "preview": True,
            "content_hash": content_hash,
            "title": article["title"],
            "digest": article["digest"],
            "preview_path": str(preview_path),
            "preview_safe_path": str(safe_path),
            "article": _redact_article(article),
        }

    club_id = str(spec["club_id"])
    own_client = client is None
    if client is None:
        client = WechatClient(config)
    submitted = False
    record = session.scalar(
        select(PublicationRecord).where(
            PublicationRecord.edition_id == edition_id,
            PublicationRecord.channel_id == "wechat",
        )
    )
    try:
        if not client.configured:
            raise RuntimeError("未配置微信公众号密钥, 无法推送草稿")
        if record is not None and record.status not in ("failed", "deleted"):
            if (
                record.status == "pushed"
                and record.external_id
                and record.payload.get("content_hash") == content_hash
                and record.payload.get("account_fingerprint") == client.account_fingerprint
            ):
                return {
                    "edition_id": edition_id,
                    "preview": False,
                    "draft_media_id": record.external_id,
                    "content_hash": content_hash,
                    "title": article["title"],
                    "digest": article["digest"],
                    "preview_path": str(preview_path),
                    "reused": True,
                }
            raise RuntimeError(
                "已有草稿/发布记录, 拒绝重复创建: 内容或账号变化请先核对并删除旧草稿; "
                "push_uncertain 必须先在草稿箱核对远端结果"
            )
        if record is not None and record.external_id:
            raise RuntimeError("失败记录仍有远端草稿 ID, 请先核对旧草稿, 拒绝重复创建")
        cover_media_id = _resolve_cover_media_id(client, cover_candidates)
        if not cover_media_id:
            raise RuntimeError("没有可用的封面图片, 请配置 --cover-image-url 或确保 Edition 有配图")

        content = upload_template_assets(article["content"], assets, client)
        if config.upload_inline_images or gallery_urls:
            content = _upload_inline_images(
                content,
                article_images if config.upload_inline_images else {},
                client,
                required_urls=gallery_urls,
            )
        article["content"] = content
        safe_path.write_text(content, encoding="utf-8")
        article["thumb_media_id"] = cover_media_id
        payload = _publication_payload(article, content_hash, preview_path)
        payload["account_fingerprint"] = client.account_fingerprint
        # 在非幂等的 draft/add 前持久化意图。进程/连接中断时拒绝自动再创建。
        record = session.scalar(
            select(PublicationRecord).where(
                PublicationRecord.edition_id == edition_id,
                PublicationRecord.channel_id == "wechat",
            )
        )
        if record is not None and record.status not in ("failed", "deleted"):
            raise RuntimeError("另一操作已有推送意图, 拒绝重复创建")
        _record_publication(
            session,
            club_id=club_id,
            business_date=business_date,
            edition_id=edition_id,
            channel_id="wechat",
            status="push_uncertain",
            payload=payload,
        )
        session.commit()
        submitted = True
        media_id = client.add_draft(article)
        record = session.scalar(
            select(PublicationRecord).where(
                PublicationRecord.edition_id == edition_id,
                PublicationRecord.channel_id == "wechat",
            )
        )
        assert record is not None
        record.external_id = media_id
        _update_publication(record, status="pushed", payload_merge=payload)
        session.commit()
        return {
            "edition_id": edition_id,
            "preview": False,
            "draft_media_id": media_id,
            "content_hash": content_hash,
            "title": article["title"],
            "digest": article["digest"],
            "preview_path": str(preview_path),
            "reused": False,
        }
    except Exception as exc:
        if submitted:
            # 已持久化的不确定记录不能被失败重试覆盖; 先查草稿箱再人工处理。
            session.rollback()
            if isinstance(exc, WechatApiError) and exc.errcode is not None:
                rejected = session.scalar(
                    select(PublicationRecord).where(
                        PublicationRecord.edition_id == edition_id,
                        PublicationRecord.channel_id == "wechat",
                    )
                )
                if rejected is not None:
                    _update_publication(rejected, status="failed", error=str(exc))
                    session.commit()
        elif record is None or (record.status in ("failed", "deleted") and not record.external_id):
            _record_publication(
                session,
                club_id=club_id,
                business_date=business_date,
                edition_id=edition_id,
                channel_id="wechat",
                status="failed",
                error=str(exc),
                payload=_publication_payload(article, content_hash, preview_path),
            )
        raise
    finally:
        if own_client:
            client.close()


def delete_edition_draft(
    session: Session,
    *,
    media_id: str,
    config: WechatConfig,
    client: WechatClient | None = None,
) -> dict[str, Any]:
    """删除远端草稿后同步本地记录, 保留原 ID 供审计。"""
    records = list(
        session.scalars(
            select(PublicationRecord).where(
                PublicationRecord.channel_id == "wechat",
                PublicationRecord.external_id == media_id,
            )
        )
    )
    if any(record.status in ("publishing", "published", "publish_unknown") for record in records):
        raise RuntimeError("草稿正在发布或已发布, 拒绝删除")
    own_client = client is None
    client = client or WechatClient(config)
    try:
        if any(
            record.payload.get("account_fingerprint")
            and record.payload["account_fingerprint"] != client.account_fingerprint
            for record in records
        ):
            raise RuntimeError("草稿所属账号与当前配置不一致, 拒绝删除")
        result = client.delete_draft(media_id)
        for record in records:
            record.external_id = None
            _update_publication(
                record, status="deleted", payload_merge={"deleted_media_id": media_id}
            )
        session.commit()
        return result
    finally:
        if own_client:
            client.close()


# 官方 freepublish/get: 0 成功, 1 发布中, 2 原创失败, 3 常规失败,
# 4 审核不通过, 5 用户删除, 6 系统封禁。未知状态不推断为成功。
PUBLISH_STATUS_SUCCESS = 0
PUBLISH_STATUS_FAILED = frozenset({2, 3, 4, 5, 6})


def publish_edition_draft(
    session: Session,
    *,
    edition_id: str,
    config: WechatConfig,
    client: WechatClient | None = None,
) -> dict[str, Any]:
    """把已推送的公众号草稿提交正式发布, 并轮询到终态(ADR-0020, 仅人工触发)。"""
    if config.publish_mode != "manual":
        raise RuntimeError(
            "publish_mode 不是 manual, 拒绝正式发布: 请先在 wechat.yaml 人工确认后改为 manual"
        )
    record = session.scalar(
        select(PublicationRecord).where(
            PublicationRecord.edition_id == edition_id,
            PublicationRecord.channel_id == "wechat",
        )
    )
    if record is None or not record.external_id:
        raise RuntimeError(f"Edition {edition_id} 尚未推送草稿, 请先执行 wechat push")
    if record.status == "published":
        raise RuntimeError(
            f"Edition {edition_id} 已发布(external_url={record.external_url}), 不允许重复发布"
        )
    publish_id = str((record.payload or {}).get("publish_id") or "")
    if record.status == "publishing":
        if not publish_id:
            raise RuntimeError("publishing 记录缺少 publish_id, 请先人工核对远端结果")
    elif record.status != "pushed":
        raise RuntimeError(f"草稿状态 {record.status} 不允许提交发布, 请先人工核对")
    media_id = record.external_id

    own_client = client is None
    if client is None:
        client = WechatClient(config)
    try:
        if not client.configured:
            raise RuntimeError("未配置微信公众号密钥, 无法正式发布")
        if (
            record.payload.get("account_fingerprint")
            and record.payload["account_fingerprint"] != client.account_fingerprint
        ):
            raise RuntimeError("草稿所属账号与当前配置不一致, 拒绝发布")
        if record.status == "pushed":
            _update_publication(record, status="publish_unknown")
            session.commit()
            publish_id = client.submit_freepublish(media_id)
            _update_publication(
                record,
                status="publishing",
                payload_merge={"publish_id": publish_id},
            )
            session.commit()

        deadline = time.monotonic() + config.publish_poll_timeout_seconds
        while True:
            detail = client.get_freepublish(publish_id)
            raw_status = detail.get("publish_status")
            publish_status = int(raw_status) if raw_status is not None else -1
            if publish_status == PUBLISH_STATUS_SUCCESS:
                article_url = _first_article_url(detail)
                _update_publication(
                    record,
                    status="published",
                    external_url=article_url,
                    payload_merge={"publish_id": publish_id, "publish_status": publish_status},
                )
                session.commit()
                return {
                    "edition_id": edition_id,
                    "publish_id": publish_id,
                    "status": "published",
                    "article_url": article_url,
                    "warning": None,
                }
            if publish_status in PUBLISH_STATUS_FAILED:
                _update_publication(
                    record,
                    status="publish_failed",
                    error=f"freepublish publish_status={publish_status}: {detail}",
                    payload_merge={"publish_id": publish_id, "publish_status": publish_status},
                )
                session.commit()
                raise RuntimeError(f"正式发布失败: {detail}")
            if time.monotonic() >= deadline:
                _update_publication(
                    record,
                    status="publishing",
                    error=f"轮询超时({config.publish_poll_timeout_seconds}s), 任务仍在发布中",
                    payload_merge={"publish_id": publish_id, "publish_status": publish_status},
                )
                session.commit()
                return {
                    "edition_id": edition_id,
                    "publish_id": publish_id,
                    "status": "publishing",
                    "article_url": None,
                    "warning": "轮询超时, 再次执行 publish 将沿用 publish_id 继续查询",
                }
            time.sleep(config.publish_poll_interval_seconds)
    except Exception as exc:
        session.rollback()
        if record.status in ("publishing", "publish_unknown"):
            _update_publication(record, status=record.status, error=type(exc).__name__)
            session.commit()
        raise
    finally:
        if own_client:
            client.close()


def _first_article_url(detail: dict[str, Any]) -> str | None:
    articles = ((detail.get("article_detail") or {}).get("item")) or []
    for article in articles:
        url = str(article.get("article_url") or "")
        if url:
            return url
    return None


def _update_publication(
    record: PublicationRecord,
    *,
    status: str,
    external_url: str | None = None,
    error: str | None = None,
    payload_merge: dict[str, Any] | None = None,
) -> None:
    record.status = status
    if external_url is not None:
        record.external_url = external_url
    record.last_error = error
    if payload_merge:
        payload = dict(record.payload or {})
        payload.update(payload_merge)
        record.payload = payload


def _record_publication(
    session: Session,
    *,
    club_id: str,
    business_date: str,
    edition_id: str,
    channel_id: str,
    status: str,
    external_id: str | None = None,
    error: str | None = None,
    payload: dict[str, Any] | None = None,
) -> None:
    """按 (edition_id, channel_id) 幂等写入发布记录。"""
    record = session.scalar(
        select(PublicationRecord).where(
            PublicationRecord.edition_id == edition_id,
            PublicationRecord.channel_id == channel_id,
        )
    )
    if record is None:
        record = PublicationRecord(
            club_id=club_id,
            business_date=business_date,
            edition_id=edition_id,
            channel_id=channel_id,
            status=status,
            external_id=external_id,
            last_error=error,
            payload=payload or {},
            attempt_count=1,
        )
        session.add(record)
    else:
        record.status = status
        if external_id is not None:
            record.external_id = external_id
        record.last_error = error
        if payload:
            record.payload = payload
        record.attempt_count += 1
    session.flush()


def _publication_payload(
    article: dict[str, Any],
    content_hash: str,
    preview_path: Path,
) -> dict[str, Any]:
    """只保存发布元数据, 不把整篇 HTML 混入审计记录。"""
    return {
        "title": article.get("title"),
        "digest": article.get("digest"),
        "content_hash": content_hash,
        "preview_path": str(preview_path),
        "content_length": len(str(article.get("content") or "")),
    }


def _apply_defaults(article: dict[str, Any], config: WechatConfig) -> None:
    defaults = config.defaults
    article.setdefault("author", defaults.author)
    if defaults.digest:
        article.setdefault("digest", defaults.digest)
    if defaults.content_source_url:
        article.setdefault("content_source_url", defaults.content_source_url)
    article.setdefault("need_open_comment", defaults.need_open_comment)
    article.setdefault("only_fans_can_comment", defaults.only_fans_can_comment)


def _resolve_cover_media_id(client: WechatClient, candidates: list[str]) -> str | None:
    for url in candidates:
        try:
            content, filename, content_type = _download_image(url)
        except httpx.HTTPError:
            continue
        try:
            return client.upload_thumb_image(content, filename, content_type).media_id
        except WechatApiError:
            # 微信接口拒绝不能伪装成图片缺失, 尤其是 IP 白名单/密钥/权限错误。
            raise
        except Exception:
            continue
    return None


def _upload_inline_images(
    html_text: str,
    article_images: dict[str, str],
    client: WechatClient,
    *,
    required_urls: set[str] | None = None,
) -> str:
    result = html_text
    for original_url in sorted(set(article_images.values()) | (required_urls or set())):
        if not original_url:
            continue
        try:
            content, filename, content_type = _download_image(original_url)
            uploaded_url = client.upload_inline_image(content, filename, content_type)
            result = result.replace(
                html.escape(original_url, quote=True), html.escape(uploaded_url, quote=True)
            )
        except Exception:
            if original_url in (required_urls or set()):
                raise
            # 图片上传失败不应中断整篇草稿; 保留原 URL, 由人工复核。
            continue
    return result


def _download_image(url: str) -> tuple[bytes, str, str]:
    response = httpx.get(url, timeout=30.0, follow_redirects=True)
    response.raise_for_status()
    suffix = _image_suffix(url, response.headers.get("content-type"))
    content_type = response.headers.get("content-type") or "image/jpeg"
    return response.content, f"wechat-image{suffix}", content_type


def _image_suffix(url: str, content_type: str | None) -> str:
    lowered = url.lower()
    if ".png" in lowered:
        return ".png"
    if ".gif" in lowered:
        return ".gif"
    if ".webp" in lowered:
        return ".webp"
    if content_type and "png" in content_type:
        return ".png"
    if content_type and "gif" in content_type:
        return ".gif"
    return ".jpg"


def _enrich_story(session: Session, story_id: str, fallback_category: str) -> dict[str, str]:
    member_ids = list(
        session.scalars(
            select(StoryMemberRecord.news_item_id).where(StoryMemberRecord.story_id == story_id)
        )
    )
    items = (
        list(session.scalars(select(NewsItemRecord).where(NewsItemRecord.id.in_(member_ids))))
        if member_ids
        else []
    )
    image_url = next((item.image_url for item in items if item.image_url), "")
    published_at = _latest_published_at(items)
    category = next((item.category for item in items if item.category), fallback_category)
    meta_formatted = _format_meta(published_at, category)
    return {"image_url": image_url, "meta_formatted": meta_formatted}


def _latest_published_at(items: list[NewsItemRecord]) -> datetime | None:
    times = [item.published_at for item in items if item.published_at is not None]
    return max(times) if times else None


def _format_meta(published_at: datetime | None, category: str | None) -> str:
    parts: list[str] = []
    if published_at is not None:
        parts.append(published_at.astimezone(ZoneInfo("Asia/Shanghai")).strftime("%Y.%m.%d %H:%M"))
    if category:
        parts.append(category)
    return " · ".join(parts)


def _first_source(item: dict[str, Any]) -> dict[str, str]:
    refs = item.get("source_refs") or []
    if not refs:
        return {}
    ref = refs[0]
    if isinstance(ref, dict):
        return {
            "url": str(ref.get("url") or ""),
            "source_name": str(ref.get("source_name") or ref.get("name") or "来源"),
        }
    return {}


def _redact_article(article: dict[str, Any]) -> dict[str, Any]:
    """预览时只保留关键元数据, 避免把完整 HTML 混入操作结果。"""
    return {
        "title": article.get("title"),
        "digest": article.get("digest"),
        "content_length": len(str(article.get("content") or "")),
        "content_hash": hashlib.sha256(
            str(article.get("content") or "").encode("utf-8")
        ).hexdigest(),
    }
