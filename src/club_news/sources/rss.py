# 中文业务说明: 通用 RSS/Atom 列表适配器。

"""Generic RSS/Atom list adapter."""

from __future__ import annotations

from datetime import datetime
from typing import Any, cast

import feedparser  # type: ignore[import-untyped]

from club_news.config.models import SourceConfig
from club_news.domain.news import NewsItem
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
                    language=source.language or getattr(feed.feed, "language", None),
                    summary=getattr(entry, "summary", None),
                    image_url=_first_image(entry),
                    category=categories[0] if categories else None,
                )
            )
        return CollectionResult(items=items, artifacts=[_artifact(response)])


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
