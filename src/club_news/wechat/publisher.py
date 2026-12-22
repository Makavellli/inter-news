"""EditionSpec -> 微信公众号草稿的编排与发布。"""

from __future__ import annotations

import hashlib
import html
import json
import re
import tempfile
import time
from copy import deepcopy
from datetime import datetime
from pathlib import Path
from typing import Any, cast
from zoneinfo import ZoneInfo

import httpx
from sqlalchemy import select
from sqlalchemy.dialects.sqlite import insert as sqlite_insert
from sqlalchemy.engine import CursorResult
from sqlalchemy.orm import Session

from club_news.config.models import ConfigBundle, WechatCardPolicy, WechatConfig, WechatTypography
from club_news.pipeline.compose import load_edition_spec
from club_news.pipeline.editorial_checks import photo_key
from club_news.pipeline.snapshot import snapshot_content_hash
from club_news.pipeline.stage_artifact import add_artifact_input, record_artifact
from club_news.storage.models import (
    NewsItemRecord,
    PublicationRecord,
    StageArtifactRecord,
    StoryMemberRecord,
)
from club_news.wechat.assets import (
    embed_preview_assets,
    load_template_assets,
    upload_template_assets,
)
from club_news.wechat.card import build_card_metadata, compact_title
from club_news.wechat.client import WechatApiError, WechatClient
from club_news.wechat.delivery import (
    DeliveryPending,
    reconcile_uncertain,
    save_manifest,
    verify_receipt,
)
from club_news.wechat.recovery import complete_recovery, schedule_recovery
from club_news.wechat.renderer import body_media_layout, render_body_html, render_wechat_draft_html
from club_news.wechat.review import (
    CONFIRM_PROMPT_ID,
    COPYEDIT_PROMPT_ID,
    PROMPT_ID,
    DraftReviewBlocked,
    finalize_confirmed_repairs,
    latest_draft_review,
    repeats_context,
    review_draft,
)
from club_news.wechat.review import (
    CONTRACT_VERSION as REVIEW_CONTRACT_VERSION,
)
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
    review_bundle: ConfigBundle | None = None,
    review_only: bool = False,
) -> dict[str, Any]:
    """所有入口共用恢复队列, 预览及单独审稿不触发投递或补偿。"""
    arguments: dict[str, Any] = dict(
        edition_id=edition_id,
        config=config,
        config_root=config_root,
        outputs_root=outputs_root,
        issue_no=issue_no,
        cover_image_url=cover_image_url,
        preview=preview,
        review_bundle=review_bundle,
        review_only=review_only,
    )
    if preview or review_only:
        return _push_edition_draft_once(session, client=client, **arguments)
    own_client = client is None
    client = client or WechatClient(config)
    spec = load_edition_spec(session, edition_id)
    binding = {
        "edition_hash": snapshot_content_hash(spec),
        "account": client.account_fingerprint,
        "config_hash": snapshot_content_hash(
            {
                "wechat": config.model_dump(mode="json"),
                "issue_no": issue_no,
                "cover_image_url": cover_image_url,
                "ai": review_bundle.ai.model_dump(mode="json") if review_bundle else None,
                "prompts": {
                    key: review_bundle.prompts[key].model_dump(mode="json")
                    for key in (PROMPT_ID, CONFIRM_PROMPT_ID, COPYEDIT_PROMPT_ID)
                    if review_bundle and key in review_bundle.prompts
                },
            }
        ),
    }
    try:
        schedule_recovery(
            session,
            edition_id=edition_id,
            club_id=str(spec["club_id"]),
            business_date=str(spec["business_date"]),
            config=config,
            config_root=config_root,
            outputs_root=outputs_root,
            binding=binding,
            issue_no=issue_no,
            cover_image_url=cover_image_url,
            error=None,
            active_timeout_seconds=review_bundle.app.job.max_runtime_minutes * 60
            if review_bundle
            else 3600,
        )
        result = _push_edition_draft_once(session, client=client, **arguments)
        complete_recovery(session, edition_id, result, binding)
        return result
    except Exception as exc:
        schedule_recovery(
            session,
            edition_id=edition_id,
            club_id=str(spec["club_id"]),
            business_date=str(spec["business_date"]),
            config=config,
            config_root=config_root,
            outputs_root=outputs_root,
            binding=binding,
            issue_no=issue_no,
            cover_image_url=cover_image_url,
            error=exc,
        )
        raise
    finally:
        if own_client:
            client.close()


def _push_edition_draft_once(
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
    review_bundle: ConfigBundle | None = None,
    review_only: bool = False,
) -> dict[str, Any]:
    """把指定 Edition 渲染为公众号草稿并推送到草稿箱。"""
    spec = load_edition_spec(session, edition_id)
    record = session.scalar(
        select(PublicationRecord).where(
            PublicationRecord.edition_id == edition_id,
            PublicationRecord.channel_id == "wechat",
        )
    )
    # 旧回执按原指纹对账, 避免升级后因移除旧配图而失去复用能力。
    legacy_delivery = (
        record is not None
        and record.status not in ("failed", "deleted")
        and "skipped_duplicate_photos" not in record.payload
    )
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
    used_photos = {photo_key(url) for url in gallery_urls}
    skipped_photos = []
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
            image_url = enriched["image_url"]
            gallery = module.get("render_hints", {}).get("body_media", {}).get(story_id)
            if image_url and not gallery:
                key = photo_key(image_url)
                if key in used_photos and not legacy_delivery:
                    skipped_photos.append({"story_id": story_id, "url": image_url})
                else:
                    used_photos.add(key)
                    article_images[story_id] = image_url
            article_meta[story_id] = {
                "meta_formatted": enriched["meta_formatted"],
                "image_url": enriched["image_url"],
            }
            if enriched["image_url"]:
                cover_candidates.append(enriched["image_url"])

    card_overrides: dict[str, str] = {}
    card_basis: dict[str, str] = {}

    def render() -> tuple[dict[str, Any], str]:
        result, markup = build_draft_article(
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
        _apply_defaults(result, config)
        for field in ("title", "digest"):
            if field in card_basis and card_basis[field] != result[field]:
                card_overrides.pop(field, None)
            card_basis[field] = result[field]
        result.update(card_overrides)
        result["content"] = sanitize_wechat_html(markup)
        return result, markup

    article, html_text = render()
    assets = load_template_assets(html_text, template_path)

    def fingerprint(candidate: dict[str, Any]) -> str:
        # 上传返回的随机 media_id 不参与指纹。
        return hashlib.sha256(
            json.dumps(
                {
                    "article": candidate,
                    "covers": cover_candidates,
                    "inline": config.upload_inline_images,
                    **(
                        {
                            "template_assets": {
                                asset.reference: asset.content_hash for asset in assets
                            }
                        }
                        if assets
                        else {}
                    ),
                },
                ensure_ascii=False,
                sort_keys=True,
            ).encode("utf-8")
        ).hexdigest()

    input_content_hash = content_hash = fingerprint(article)
    output_dir = outputs_root / business_date / str(spec["club_id"]) / "wechat"
    output_dir.mkdir(parents=True, exist_ok=True)
    preview_path = output_dir / f"{edition_id}.html"
    preview_path.write_text(embed_preview_assets(html_text, assets), encoding="utf-8")
    # 微信安全版: 供人工复制粘贴, 去掉渐变/阴影/flex 等微信易丢样式
    safe_path = output_dir / f"{edition_id}.wechat-safe.html"
    safe_path.write_text(embed_preview_assets(article["content"], assets), encoding="utf-8")

    if preview:
        if (
            record is not None
            and record.status == "pushed"
            and record.payload.get("input_content_hash") == input_content_hash
            and (reviewed_path := Path(record.payload["preview_path"])).is_file()
        ):
            reviewed_safe = reviewed_path.with_suffix(".wechat-safe.html")
            return {
                "edition_id": edition_id,
                "preview": True,
                "content_hash": record.payload["content_hash"],
                "title": record.payload["title"],
                "digest": record.payload["digest"],
                "preview_path": str(reviewed_path),
                "preview_safe_path": str(reviewed_safe),
                "article": _redact_article(
                    {
                        "title": record.payload["title"],
                        "digest": record.payload["digest"],
                        "content": reviewed_safe.read_text(encoding="utf-8"),
                    }
                ),
            }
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

    def run_review(bundle: ConfigBundle, *, force: bool = False) -> dict[str, Any]:
        return review_draft(
            session,
            spec=spec,
            article=article,
            content_hash=content_hash,
            output_dir=output_dir,
            ai=bundle.ai,
            prompt=bundle.prompts.get(PROMPT_ID),
            confirm_prompt=bundle.prompts.get(CONFIRM_PROMPT_ID),
            copyedit_prompt=bundle.prompts.get(COPYEDIT_PROMPT_ID),
            force=force,
        )

    if review_only:
        if review_bundle is None:
            raise ValueError("审稿操作缺少模型配置")
        return run_review(review_bundle, force=True)

    club_id = str(spec["club_id"])
    own_client = client is None
    if client is None:
        client = WechatClient(config)
    submitted = False
    try:
        if not client.configured:
            raise RuntimeError("未配置微信公众号密钥, 无法推送草稿")
        if record is not None and record.status in ("push_uncertain", "verifying", "verify_failed"):
            if (
                record.payload.get("account_fingerprint") != client.account_fingerprint
                or record.payload.get("input_content_hash", record.payload.get("content_hash"))
                != input_content_hash
            ):
                raise RuntimeError("待核对草稿的内容或账号已变化, 拒绝自动补推")
            if record.external_id:
                verify_receipt(session, record, client, output_dir)
            else:
                reconcile_uncertain(
                    session, record, client, output_dir, config.reconciliation_grace_seconds
                )
        if record is not None and record.status not in ("failed", "deleted"):
            if (
                record.status == "pushed"
                and record.external_id
                and record.payload.get("input_content_hash", record.payload.get("content_hash"))
                == input_content_hash
                and record.payload.get("account_fingerprint") == client.account_fingerprint
            ):
                if record.payload.get("delivery"):
                    verify_receipt(session, record, client, output_dir)
                return {
                    "edition_id": edition_id,
                    "preview": False,
                    "draft_media_id": record.external_id,
                    "content_hash": record.payload["content_hash"],
                    "title": record.payload.get("title", article["title"]),
                    "digest": record.payload.get("digest", article["digest"]),
                    "preview_path": record.payload.get("preview_path", str(preview_path)),
                    "reused": True,
                    **{
                        key: record.payload[key]
                        for key in (
                            "review_artifact_id",
                            "review_status",
                            "copyedit_count",
                            "needs_review",
                            "review_reason",
                            "omitted_images",
                        )
                        if key in record.payload
                    },
                }
            raise RuntimeError(
                "已有草稿/发布记录, 拒绝重复创建: 内容或账号变化请先核对并删除旧草稿; "
                "push_uncertain 必须先在草稿箱核对远端结果"
            )
        if record is not None and record.external_id:
            raise RuntimeError("失败记录仍有远端草稿 ID, 请先核对旧草稿, 拒绝重复创建")
        review = None
        draft_first = config.draft_first and config.publish_mode == "draft"
        pending_reason = ""
        applied_edits: list[dict[str, Any]] = []
        review_artifact_ids: list[str] = []
        reviewed_spec_path: Path | None = None
        if review_bundle is not None and review_bundle.ai.wechat_review != "off":
            checkpoint_key = snapshot_content_hash(
                {
                    "input": input_content_hash,
                    "account": client.account_fingerprint,
                }
            )
            settings_hash = snapshot_content_hash(
                {
                    "contract": REVIEW_CONTRACT_VERSION,
                    "ai": review_bundle.ai.model_dump(mode="json"),
                    "prompts": {
                        key: review_bundle.prompts[key].model_dump(mode="json")
                        for key in (PROMPT_ID, CONFIRM_PROMPT_ID, COPYEDIT_PROMPT_ID)
                        if key in review_bundle.prompts
                    },
                }
            )
            checkpoint = _load_review_checkpoint(session, edition_id, checkpoint_key, output_dir)
            if checkpoint:
                spec = checkpoint["edition"]
                card_basis.clear()
                card_overrides.update(checkpoint["card_overrides"])
                article, restored_html = render()
                content_hash = fingerprint(article)
                if content_hash != checkpoint["content_hash"]:
                    raise ValueError("修订检查点与当前渲染不一致, 拒绝继续")
                applied_edits = checkpoint["applied_edits"]
                review_artifact_ids = checkpoint["review_artifact_ids"]
                preview_path = Path(checkpoint["preview_path"])
                safe_path = Path(checkpoint["preview_safe_path"])
                reviewed_spec_path = (
                    Path(checkpoint["reviewed_spec_path"])
                    if checkpoint.get("reviewed_spec_path")
                    else None
                )
                preview_path.write_text(
                    embed_preview_assets(restored_html, assets), encoding="utf-8"
                )
                safe_path.write_text(
                    embed_preview_assets(article["content"], assets), encoding="utf-8"
                )
                if reviewed_spec_path:
                    reviewed_spec_path.write_text(
                        json.dumps(checkpoint, ensure_ascii=False, indent=2) + "\n",
                        encoding="utf-8",
                    )
                newer = latest_draft_review(session, edition_id)
                superseded = (
                    newer is not None
                    and newer["content_hash"] == content_hash
                    and newer["artifact_id"] != checkpoint["review"]["artifact_id"]
                    and newer["reviewed_at"] > checkpoint["review"]["reviewed_at"]
                )
                if (
                    checkpoint["completed"]
                    and checkpoint["settings_hash"] == settings_hash
                    and not superseded
                ):
                    review = checkpoint["review"]
            seen_hashes = {content_hash}
            round_base = max((e["round"] for e in applied_edits), default=0)
            # 整期复审后, 已经独立确认的末轮修订可以直接收口, 不再触发轮次误拦截。
            for repair_round in range(0 if review else 4):
                review = run_review(review_bundle)
                if review["artifact_id"] not in review_artifact_ids:
                    review_artifact_ids.append(review["artifact_id"])
                if (
                    review_bundle.ai.wechat_review != "auto_edit"
                    or review["status"] == "failed"
                    or not review.get("edits")
                ):
                    break
                close_after_repairs = review["status"] != "blocked" or repair_round == 3
                if repair_round == 3:
                    covered = {(e["item_id"], e["location"], e["before"]) for e in review["edits"]}
                    if any(
                        i["severity"] == "block"
                        and (i["item_id"], i["location"], i["excerpt"]) not in covered
                        for i in review["issues"]
                    ):
                        break
                # 一轮修订作为整体生效。组合校验失败时恢复上个完整版本。
                previous_spec = deepcopy(spec)
                previous_card = card_overrides.copy()
                previous_edit_count = len(applied_edits)
                items = [item for module in spec["modules"] for item in module["items"]]
                card_prepared = False
                for edit in sorted(review["edits"], key=lambda entry: entry["item_id"] == "card"):
                    # 即使同轮还修改了其他字段, 也不接受把已确认片段直接改回原句。
                    if draft_first and any(
                        old["item_id"] == edit["item_id"]
                        and old["location"] == edit["location"]
                        and old["before"] == edit["after"]
                        and old["after"] == edit["before"]
                        for old in applied_edits[:previous_edit_count]
                    ):
                        pending_reason = "自动修订出现循环"
                        break
                    if edit["item_id"] == "card":
                        if not card_prepared:
                            # 更新自动生成的卡片基准, 替换位置仍按本轮送审字段定位。
                            render()
                            card_prepared = True
                        field = {"share_title": "title", "digest": "digest"}[edit["location"]]
                        target = card_overrides
                        original = card_overrides.get(field, article[field])
                    else:
                        field = edit["location"]
                        target = items[int(edit["item_id"]) - 1]
                        original = target[field] or ""
                    if original.count(edit["before"]) != 1:
                        pending_reason = "审稿修订无法在对应字段唯一定位"
                        break
                    if repeats_context(original, edit["before"], edit["after"]):
                        pending_reason = "组合修订产生重复内容"
                        break
                    replacement = original.replace(edit["before"], edit["after"], 1)
                    if field == "body":
                        media: list[dict[str, str]] = next(
                            (
                                (module.get("render_hints", {}).get("body_media") or {}).get(
                                    target["story_id"], []
                                )
                                for module in spec["modules"]
                                if target in module["items"]
                            ),
                            [],
                        )
                        if media and body_media_layout(original, media) != body_media_layout(
                            replacement, media
                        ):
                            pending_reason = "组合修订会改变图片顺序或段落位置"
                            break
                    target[field] = replacement
                    applied_edits.append(
                        {
                            **edit,
                            "round": round_base + repair_round + 1,
                            "review_artifact_id": review["artifact_id"],
                        }
                    )
                if not pending_reason:
                    article, refined_html = render()
                    if fingerprint(article) in seen_hashes:
                        if not draft_first:
                            raise RuntimeError("自动修订出现循环, 已保存审核记录, 停止上传")
                        pending_reason = "自动修订出现循环"
                if pending_reason:
                    if not draft_first:
                        raise ValueError(pending_reason)
                    spec = previous_spec
                    card_basis.clear()
                    card_overrides = previous_card
                    del applied_edits[previous_edit_count:]
                    article, _ = render()
                    if fingerprint(article) != content_hash:
                        raise ValueError("无法恢复修订前的完整版本")
                    break
                content_hash = fingerprint(article)
                seen_hashes.add(content_hash)
                preview_path = output_dir / f"{edition_id}.{content_hash[:12]}.reviewed.html"
                safe_path = (
                    output_dir / f"{edition_id}.{content_hash[:12]}.reviewed.wechat-safe.html"
                )
                preview_path.write_text(
                    embed_preview_assets(refined_html, assets), encoding="utf-8"
                )
                safe_path.write_text(
                    embed_preview_assets(article["content"], assets), encoding="utf-8"
                )
                reviewed_spec_path = output_dir / f"{edition_id}.{content_hash[:12]}.reviewed.json"
                reviewed_spec_path.write_text(
                    json.dumps(
                        {
                            "edition": spec,
                            "card_overrides": card_overrides,
                            "applied_edits": applied_edits,
                            "review_artifact_ids": review_artifact_ids,
                        },
                        ensure_ascii=False,
                        indent=2,
                    )
                    + "\n",
                    encoding="utf-8",
                )
                if close_after_repairs:
                    review = finalize_confirmed_repairs(session, review, content_hash, output_dir)
                    review_artifact_ids.append(review["artifact_id"])
                _save_review_checkpoint(
                    session,
                    edition_id,
                    checkpoint_key,
                    output_dir,
                    {
                        "edition": spec,
                        "card_overrides": card_overrides,
                        "applied_edits": applied_edits,
                        "review_artifact_ids": review_artifact_ids,
                        "content_hash": content_hash,
                        "settings_hash": settings_hash,
                        "preview_path": str(preview_path),
                        "preview_safe_path": str(safe_path),
                        "reviewed_spec_path": str(reviewed_spec_path),
                        "review": review,
                        "completed": close_after_repairs,
                    },
                )
                if close_after_repairs:
                    break
            assert review is not None
            if review_bundle.ai.wechat_review in ("enforce", "auto_edit") and review["status"] in (
                "blocked",
                "failed",
            ):
                if not draft_first or review_bundle.ai.wechat_review != "auto_edit":
                    raise DraftReviewBlocked(review)
                pending_reason = pending_reason or (
                    f"仍有 {review['blocking_count']} 项重大问题"
                    if review["status"] == "blocked"
                    else str(review.get("error") or "审稿未完成")
                )
            _save_review_checkpoint(
                session,
                edition_id,
                checkpoint_key,
                output_dir,
                {
                    "edition": spec,
                    "card_overrides": card_overrides,
                    "applied_edits": applied_edits,
                    "review_artifact_ids": review_artifact_ids,
                    "content_hash": content_hash,
                    "settings_hash": settings_hash,
                    "preview_path": str(preview_path),
                    "preview_safe_path": str(safe_path),
                    "reviewed_spec_path": str(reviewed_spec_path) if reviewed_spec_path else None,
                    "review": review,
                    "completed": not pending_reason,
                },
            )
        if pending_reason:
            prefix = config.pending_review_prefix.strip()
            if not prefix:
                raise ValueError("待复核草稿必须有提示前缀")
            article["title"] = prefix + compact_title(
                article["title"], config.card.title_max_chars - len(prefix)
            )
            content_hash = fingerprint(article)
        cover_media_id = _resolve_cover_media_id(
            client, list(dict.fromkeys([*cover_candidates, *sorted(gallery_urls)]))
        )
        if not cover_media_id:
            raise RuntimeError("没有可用的封面图片, 请配置 --cover-image-url 或确保 Edition 有配图")

        content = upload_template_assets(article["content"], assets, client)
        omitted_images: list[dict[str, str]] = []
        if config.upload_inline_images or gallery_urls:
            content = _upload_inline_images(
                content,
                article_images if config.upload_inline_images else {},
                client,
                required_urls=gallery_urls,
                omissions=omitted_images,
                draft_first=draft_first,
            )
        article["content"] = content
        safe_path.write_text(content, encoding="utf-8")
        article["thumb_media_id"] = cover_media_id
        payload = _publication_payload(article, content_hash, preview_path)
        payload["omitted_images"] = omitted_images
        if pending_reason:
            payload.update(needs_review=True, review_reason=pending_reason)
        payload["skipped_duplicate_photos"] = skipped_photos
        payload["account_fingerprint"] = client.account_fingerprint
        if content_hash != input_content_hash:
            payload["input_content_hash"] = input_content_hash
        if review:
            payload["review_artifact_id"] = review["artifact_id"]
            payload["review_status"] = review["status"]
            payload["copyedit_count"] = len(applied_edits)
            payload["applied_edits"] = applied_edits
            payload["review_artifact_ids"] = review_artifact_ids
            payload["verification_method"] = (
                "pending_review"
                if pending_reason
                else review.get("verification_method", "whole_review")
            )
            if reviewed_spec_path:
                payload["reviewed_spec_path"] = str(reviewed_spec_path)
        payload["delivery"] = save_manifest(output_dir, edition_id, article)
        # 原子抢占非幂等 draft/add, CLI 与补推队列并发时也只有一个发送者。
        if not _claim_submission(session, club_id, business_date, edition_id, payload):
            session.expire_all()
            raise DeliveryPending("该稿件已有投递请求, 将先核对远端结果")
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
        _update_publication(record, status="verifying", payload_merge=payload)
        session.commit()
        verify_receipt(session, record, client, output_dir)
        return {
            "edition_id": edition_id,
            "preview": False,
            "draft_media_id": media_id,
            "content_hash": content_hash,
            "title": article["title"],
            "digest": article["digest"],
            "preview_path": str(preview_path),
            "reused": False,
            "omitted_images": omitted_images,
            "needs_review": bool(pending_reason),
            "review_reason": pending_reason,
            **(
                {
                    "review_artifact_id": review["artifact_id"],
                    "review_status": review["status"],
                    "copyedit_count": len(applied_edits),
                }
                if review
                else {}
            ),
        }
    except DraftReviewBlocked:
        raise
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
                    if rejected.external_id:
                        raise
                    _update_publication(rejected, status="failed", error=str(exc))
                    session.commit()
        else:
            record = session.scalar(
                select(PublicationRecord)
                .where(
                    PublicationRecord.edition_id == edition_id,
                    PublicationRecord.channel_id == "wechat",
                )
                .execution_options(populate_existing=True)
            )
        if not submitted and (
            record is None or (record.status in ("failed", "deleted") and not record.external_id)
        ):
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


def _claim_submission(
    session: Session, club_id: str, business_date: str, edition_id: str, payload: dict[str, Any]
) -> bool:
    statement = (
        sqlite_insert(PublicationRecord)
        .values(
            club_id=club_id,
            business_date=business_date,
            edition_id=edition_id,
            channel_id="wechat",
            status="push_uncertain",
            payload=payload,
            attempt_count=1,
        )
        .on_conflict_do_update(
            index_elements=["edition_id", "channel_id"],
            set_={
                "status": "push_uncertain",
                "payload": payload,
                "last_error": None,
                "attempt_count": PublicationRecord.attempt_count + 1,
            },
            where=PublicationRecord.status.in_(("failed", "deleted"))
            & PublicationRecord.external_id.is_(None),
        )
    )
    return cast(CursorResult[Any], session.execute(statement)).rowcount == 1


def _load_review_checkpoint(
    session: Session,
    edition_id: str,
    binding: str,
    output_dir: Path,
) -> dict[str, Any] | None:
    row = session.scalar(
        select(StageArtifactRecord)
        .where(
            StageArtifactRecord.artifact_type == "wechat_checkpoint",
            StageArtifactRecord.scope_key == edition_id,
            StageArtifactRecord.config_hash == binding,
        )
        .order_by(StageArtifactRecord.created_at.desc(), StageArtifactRecord.id.desc())
        .limit(1)
    )
    if row is None:
        return None
    path = Path(row.storage_ref or "").resolve()
    if path.parent != output_dir.resolve():
        raise ValueError("修订检查点路径不合法")
    state: dict[str, Any] = json.loads(path.read_text(encoding="utf-8"))
    if (
        snapshot_content_hash(state) != row.content_hash
        or state["edition"]["edition_id"] != edition_id
    ):
        raise ValueError("修订检查点内容校验失败")
    return state


def _save_review_checkpoint(
    session: Session,
    edition_id: str,
    binding: str,
    output_dir: Path,
    state: dict[str, Any],
) -> None:
    content_hash = snapshot_content_hash(state)
    path = output_dir / f"{edition_id}.{content_hash[:16]}.checkpoint.json"
    if not path.is_file():
        with tempfile.NamedTemporaryFile(
            mode="w", encoding="utf-8", dir=output_dir, suffix=".tmp", delete=False
        ) as stream:
            json.dump(state, stream, ensure_ascii=False, indent=2)
            temp_path = Path(stream.name)
        temp_path.replace(path)
    row = record_artifact(
        session,
        artifact_type="wechat_checkpoint",
        scope_key=edition_id,
        content_hash=content_hash,
        config_hash=binding,
        storage_ref=str(path.resolve()),
    )
    for review_id in state["review_artifact_ids"]:
        add_artifact_input(
            session, output_artifact_id=row.id, input_artifact_id=review_id, role="review_progress"
        )
    session.commit()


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
    elif record.payload.get("needs_review"):
        raise RuntimeError("待复核草稿禁止正式发布, 请完成审核并生成新的已审版本")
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


_IMAGE_REJECTIONS = {40004, 40005, 40009}


def _resolve_cover_media_id(client: WechatClient, candidates: list[str]) -> str | None:
    last_rejection = None
    for url in candidates:
        try:
            content, filename, content_type = _download_image(url)
        except httpx.HTTPError:
            continue
        try:
            media_id = client.upload_thumb_image(content, filename, content_type).media_id
            if media_id:
                return media_id
        except WechatApiError as exc:
            if exc.errcode in _IMAGE_REJECTIONS:
                last_rejection = exc
                continue
            # 微信接口拒绝不能伪装成图片缺失, 尤其是 IP 白名单/密钥/权限错误。
            raise
        except Exception:
            continue
    if last_rejection:
        raise last_rejection
    return None


def _upload_inline_images(
    html_text: str,
    article_images: dict[str, str],
    client: WechatClient,
    *,
    required_urls: set[str] | None = None,
    omissions: list[dict[str, str]] | None = None,
    draft_first: bool = False,
) -> str:
    result = html_text
    for original_url in sorted(set(article_images.values()) | (required_urls or set())):
        if not original_url:
            continue
        source = html.escape(original_url, quote=True)
        for attempt in range(2):
            try:
                content, filename, content_type = _download_image(original_url)
                uploaded_url = client.upload_inline_image(content, filename, content_type)
            except (httpx.HTTPError, WechatApiError) as exc:
                if isinstance(exc, WechatApiError) and exc.errcode not in _IMAGE_REJECTIONS:
                    raise
                if not attempt and isinstance(exc, httpx.HTTPError):
                    continue
                required = original_url in (required_urls or set())
                if required and not draft_first:
                    raise
                # 清单只包含实际能上传的图。只删除对应标签, 不替换正文里的同名链接。
                pattern = r'<img\b[^>]*?\ssrc="' + re.escape(source) + r'"[^>]*>'
                result, removed = re.subn(pattern, "", result)
                if not removed and source in result:
                    raise
                if omissions is not None and removed:
                    omissions.append(
                        {
                            "url": original_url,
                            "kind": "gallery" if required else "illustration",
                            "reason": type(exc).__name__,
                        }
                    )
                break
            result = result.replace(
                f'src="{source}"', f'src="{html.escape(uploaded_url, quote=True)}"'
            )
            break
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
