# 中文业务说明: Inter 官网适配器, 解析 __NEXT_DATA__。

"""Inter.it official news adapter (Next.js __NEXT_DATA__ based)."""

from __future__ import annotations

import json
import re
from contextlib import suppress
from datetime import datetime
from typing import Any
from urllib.parse import urlsplit

from club_news.config.models import SourceConfig
from club_news.domain.news import NewsItem
from club_news.extraction.normalize_url import normalize_url
from club_news.extraction.time import parse_datetime
from club_news.sources.base import CollectionResult, RetrievedArtifact, SourceAdapter, SourceError
from club_news.sources.http import HttpClient, HttpResponse, body_hash, utcnow

NEXT_DATA_RE = re.compile(
    r'<script id="__NEXT_DATA__" type="application/json"[^>]*>(.*?)</script>',
    re.DOTALL,
)
MAX_CAROUSEL_PHOTOS = 3


class InterOfficialSourceAdapter(SourceAdapter):
    source_type = "webpage"

    def supports(self, source: SourceConfig) -> bool:
        return source.type == "webpage" and source.id == "inter_official_news"

    async def collect(
        self,
        source: SourceConfig,
        since: datetime,
        http: HttpClient,
    ) -> CollectionResult:
        if source.homepage is None:
            raise SourceError(f"source {source.id} requires homepage", kind="config")
        list_url = str(source.homepage)
        list_response = await http.get(list_url)
        data = parse_next_data(list_response.text)
        if data is None:
            raise SourceError(f"no __NEXT_DATA__ found in {list_url}", kind="parse")
        page_props = data.get("props", {}).get("pageProps", {}) or {}
        if not isinstance(page_props, dict):
            raise SourceError("unexpected pageProps shape", kind="parse")

        candidates: list[Any] = []
        for bucket in ("newsCarousel", "moreNews"):
            candidates.extend(page_props.get(bucket) or [])
        page = page_props.get("page") or {}
        now_trending = page.get("nowTrending") or {}
        articles = now_trending.get("articlesCollection") or {}
        candidates.extend(articles.get("items") or [])

        artifacts = [_artifact(list_response)]
        items: list[NewsItem] = []
        seen: set[str] = set()
        for candidate in candidates:
            if not isinstance(candidate, dict):
                continue
            if candidate.get("pageType") not in {None, "article"}:
                continue
            if candidate.get("published") is False:
                continue
            slug = candidate.get("slug")
            if not slug:
                continue
            url = f"https://www.inter.it/en/news/{slug}"
            canonical_url = normalize_url(url)
            if canonical_url in seen:
                continue
            seen.add(canonical_url)

            published_raw = candidate.get("date")
            published_at = parse_datetime(published_raw)
            if published_at is not None and published_at < since:
                continue

            content = None
            body_media: list[dict[str, str]] = []
            if source.fetch.include_detail:
                detail_response = await http.get(url)
                artifacts.append(_artifact(detail_response))
                detail_data = parse_next_data(detail_response.text)
                if detail_data is not None:
                    detail_props = detail_data.get("props", {}).get("pageProps", {}) or {}
                    page = detail_props.get("page", {}) or {}
                    if isinstance(detail_props, dict) and isinstance(page, dict):
                        content = extract_article_text(detail_props, page)
                        body_media = extract_body_media(detail_props)
                        detail_published_raw = page.get("date")
                        detail_published_at = parse_datetime(detail_published_raw)
                        if detail_published_at is not None:
                            published_raw = detail_published_raw
                            published_at = detail_published_at

            if published_at is not None and published_at < since:
                continue

            categories = [
                str(item.get("title"))
                for item in (candidate.get("categoriesCollection") or {}).get("items", [])
                if item.get("title")
            ]
            items.append(
                NewsItem(
                    club_id=source.club_id,
                    source_id=source.id,
                    source_name=source.name,
                    source_type=source.type,
                    title=str(candidate.get("title") or "(untitled)"),
                    url=url,
                    canonical_url=canonical_url,
                    external_id=(candidate.get("sys") or {}).get("id"),
                    published_at=published_at,
                    published_raw=published_raw,
                    collected_at=utcnow(),
                    language=source.language or "en",
                    content=content,
                    image_url=header_image(candidate.get("headerImage")),
                    category=categories[0] if categories else None,
                    data={
                        "access_level": candidate.get("accessLevel"),
                        "categories": categories,
                        "body_media": body_media,
                    },
                )
            )
        return CollectionResult(items=items, artifacts=artifacts)


def parse_next_data(html: str) -> dict[str, Any] | None:
    match = NEXT_DATA_RE.search(html)
    if not match:
        return None
    try:
        value = json.loads(match.group(1))
    except json.JSONDecodeError:
        return None
    return value if isinstance(value, dict) else None


def header_image(value: Any) -> str | None:
    if isinstance(value, dict):
        return value.get("src")
    if isinstance(value, list) and value and isinstance(value[0], dict):
        return value[0].get("src")
    return None


def extract_article_text(props: dict[str, Any], page: dict[str, Any]) -> str | None:
    """从结构化正文取文本, 相册描述单独保留为素材依据。"""
    fallback = props.get("totalText") or page.get("totalText") or None
    components = [item for item in props.get("components") or [] if isinstance(item, dict)]
    galleries = [item for item in components if _is_photo_carousel(item)]
    if not galleries:
        return fallback
    if all(
        item.get("__typename") in {"TextComponent", "SingleImageComponent"}
        or _is_photo_carousel(item)
        for item in components
    ):
        blocks = [
            _rich_text(node).strip()
            for item in components
            if item.get("__typename") == "TextComponent"
            for node in (item.get("text") or {}).get("json", {}).get("content", [])
            if isinstance(node, dict)
        ]
        if any(blocks):
            return "\n\n".join(block for block in blocks if block)
    # 未知正文组件可能有文字, 保留原汇总文本, 精确移除已识别的相册描述串。
    if isinstance(fallback, str):
        for gallery in galleries:
            descriptions = [
                item["description"]
                for item in gallery.get("images") or []
                if isinstance(item, dict)
                and isinstance(item.get("description"), str)
                and item["description"].strip()
            ]
            if descriptions:
                fallback = fallback.replace(",".join(descriptions), "")
        return fallback.strip() or None
    return str(fallback) if fallback else None


def _is_photo_carousel(component: dict[str, Any]) -> bool:
    return component.get("__typename") == "CarouselComponent" and component.get("type") == "Images"


def extract_body_media(props: dict[str, Any]) -> list[dict[str, str]]:
    """只读正文组件, 保留图文顺序; 不扫描相关推荐、广告或站点导航图片。"""
    media: list[dict[str, str]] = []
    heading = ""
    seen: set[str] = set()
    carousel_descriptions: set[str] = set()
    carousel_count = 0
    for component in props.get("components") or []:
        if not isinstance(component, dict):
            continue
        if component.get("__typename") == "TextComponent":
            paragraphs = (component.get("text") or {}).get("json", {}).get("content", [])
            heading = _rich_text(paragraphs[0]) if paragraphs else ""
        carousel = _is_photo_carousel(component)
        if not carousel and component.get("__typename") not in {
            "SingleImageComponent",
            "TextComponent",
        }:
            continue
        images = component.get("images" if carousel else "image") or []
        if isinstance(images, dict):
            images = [images]
        for asset in images:
            if not isinstance(asset, dict):
                continue
            url = asset.get("src")
            if not isinstance(url, str) or url in seen:
                continue
            parsed = urlsplit(url)
            if parsed.scheme != "https" or not parsed.hostname:
                continue
            description = str(asset.get("description") or "").strip()
            if carousel and (
                carousel_count >= MAX_CAROUSEL_PHOTOS
                or (description and description in carousel_descriptions)
            ):
                continue
            anchor_date = ""
            match = re.search(r"\b\d{1,2} [A-Za-z]+ \d{4}\b", heading)
            if match:
                with suppress(ValueError):
                    anchor_date = datetime.strptime(match.group(), "%d %B %Y").date().isoformat()
            image = {"url": url, "anchor_text": heading, "anchor_date": anchor_date}
            if carousel:
                # 保留说明作依据, 只从明确的训练图注中取画面人物。
                if description:
                    image["source_caption"] = description
                    carousel_descriptions.add(description)
                    subject = re.search(
                        r": ([^:;,]{1,70}) of .+? in action during .*?training session\b",
                        description,
                        re.IGNORECASE,
                    )
                    if subject:
                        image["caption"] = f"训练现场 · {subject.group(1).strip()}"
                carousel_count += 1
            media.append(image)
            seen.add(url)
    return media


def _rich_text(node: dict[str, Any]) -> str:
    if node.get("nodeType") == "text":
        return str(node.get("value") or "")
    return "".join(
        _rich_text(child) for child in node.get("content", []) if isinstance(child, dict)
    )


def _artifact(response: HttpResponse) -> RetrievedArtifact:
    return RetrievedArtifact(
        url=response.url,
        status_code=response.status_code,
        content_type=response.headers.get("content-type"),
        headers=response.headers,
        body_hash=body_hash(response.text),
        body_preview=response.text[:500],
        body_size=len(response.text.encode("utf-8", errors="replace")),
        fetched_at=utcnow(),
    )
