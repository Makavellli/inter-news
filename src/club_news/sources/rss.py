# 中文业务说明: 通用 RSS/Atom 列表适配器。

"""Generic RSS/Atom adapter with feed-provided article content."""

from __future__ import annotations

from datetime import datetime
from typing import Any, cast
from urllib.parse import urljoin, urlsplit

import feedparser  # type: ignore[import-untyped]
from selectolax.parser import HTMLParser

from club_news.config.models import SourceConfig
from club_news.domain.news import NewsItem
from club_news.extraction.normalize_text import normalize_text
from club_news.extraction.normalize_url import normalize_url
from club_news.extraction.time import parse_datetime
from club_news.sources.base import CollectionResult, RetrievedArtifact, SourceAdapter, SourceError
from club_news.sources.http import HttpClient, HttpResponse, body_hash, utcnow

ALLOWED_FEED_TYPES = {
    "application/rss+xml",
    "application/atom+xml",
    "application/xml",
    "text/xml",
    "text/plain",
}


class RSSSourceAdapter(SourceAdapter):
    source_type = "rss"

    def supports(self, source: SourceConfig) -> bool:
        return source.type == "rss"

    async def collect(
        self,
        source: SourceConfig,
        since: datetime,
        http: HttpClient,
    ) -> CollectionResult:
        if source.feed_url is None:
            raise SourceError(f"source {source.id} requires feed_url", kind="config")
        response = await http.get(str(source.feed_url))
        content_type = (response.headers.get("content-type") or "").split(";")[0].strip().lower()
        if content_type not in ALLOWED_FEED_TYPES:
            raise SourceError(f"unexpected content type: {content_type}", kind="parse")

        feed = feedparser.parse(response.text)
        if feed.bozo and not feed.entries:
            raise SourceError(f"invalid feed: {feed.bozo_exception}", kind="parse")

        items: list[NewsItem] = []
        for entry in feed.entries:
            link = getattr(entry, "link", None)
            if not link:
                continue
            published_raw = getattr(entry, "published", None) or getattr(entry, "updated", None)
            published_at = parse_datetime(published_raw)
            if published_at is not None and published_at < since:
                continue
            guid = getattr(entry, "id", None) or getattr(entry, "guid", None) or str(link)
            categories = _entry_categories(entry)
            content, content_image = (
                _entry_content(entry, str(link)) if source.fetch.include_detail else (None, None)
            )
            author = str(getattr(entry, "author", None) or "").strip() or None
            items.append(
                NewsItem(
                    club_id=source.club_id,
                    source_id=source.id,
                    source_name=source.name,
                    source_type=source.type,
                    title=str(getattr(entry, "title", "") or "(untitled)"),
                    url=link,
                    canonical_url=normalize_url(link),
                    external_id=str(guid),
                    published_at=published_at,
                    published_raw=published_raw,
                    collected_at=utcnow(),
                    author=author,
                    language=source.language or getattr(feed.feed, "language", None),
                    summary=getattr(entry, "summary", None),
                    content=content,
                    image_url=_first_image(entry) or content_image,
                    category=categories[0] if categories else None,
                    data={
                        "publisher_name": source.name,
                        "authors": [{"name": author, "role": ""}] if author else [],
                        "categories": categories,
                    },
                )
            )
        return CollectionResult(items=items, artifacts=[_artifact(response)])


def _entry_content(entry: Any, url: str) -> tuple[str | None, str | None]:
    """读取 Feed 内正文, 保留段落和行内文字, 不把图片说明当作新闻事实。"""
    for block in getattr(entry, "content", None) or []:
        if not isinstance(block, dict):
            continue
        value = block.get("value")
        if not isinstance(value, str) or not value.strip():
            continue
        kind = block.get("type", "text/html")
        if kind == "text/plain":
            return normalize_text(value) or None, None
        if kind not in {"text/html", "application/xhtml+xml"}:
            continue
        tree = HTMLParser(value)
        image_url = None
        for image in tree.css("img[src]"):
            candidate = urljoin(url, image.attributes.get("src", ""))
            parsed = urlsplit(candidate)
            if parsed.scheme in {"http", "https"} and parsed.hostname:
                image_url = candidate
                break
        for node in tree.css("script,style,iframe,noscript,figcaption"):
            node.decompose()
        for node in tree.css("p,h1,h2,h3,h4,h5,h6,li,blockquote"):
            node.insert_before("\n\n")
            node.insert_after("\n\n")
        for node in tree.css("br"):
            node.replace_with("\n")
        return normalize_text(tree.text(separator="", strip=False)) or None, image_url
    return None, None


def _entry_categories(entry: Any) -> list[str]:
    tags = getattr(entry, "tags", None) or []
    return [str(tag.get("term", "")) for tag in tags if tag.get("term")]


def _first_image(entry: Any) -> str | None:
    for enclosure in getattr(entry, "enclosures", None) or []:
        if str(enclosure.get("type", "")).startswith("image/"):
            return cast(str | None, enclosure.get("href"))
    media = getattr(entry, "media_content", None) or []
    if media and media[0].get("url"):
        return cast(str | None, media[0]["url"])
    return None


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
