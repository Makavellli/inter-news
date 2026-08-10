# 中文业务说明: FCInterNews 适配器, RSS 列表 + 详情正文。

"""FCInterNews adapter: RSS list plus detail page body extraction."""

from __future__ import annotations

from datetime import datetime

from selectolax.parser import HTMLParser

from club_news.config.models import SourceConfig
from club_news.sources.base import CollectionResult, SourceAdapter
from club_news.sources.http import HttpClient
from club_news.sources.rss import RSSSourceAdapter, _artifact


class FCInterNewsSourceAdapter(SourceAdapter):
    source_type = "rss"

    def supports(self, source: SourceConfig) -> bool:
        return source.type == "rss" and source.id == "fcinternews"

    async def collect(
        self,
        source: SourceConfig,
        since: datetime,
        http: HttpClient,
    ) -> CollectionResult:
        list_result = await RSSSourceAdapter().collect(source, since, http)
        artifacts = list(list_result.artifacts)
        items = list(list_result.items)
        if not source.fetch.include_detail:
            return CollectionResult(items=items, artifacts=artifacts)

        for item in items:
            response = await http.get(item.url)
            artifacts.append(_artifact(response))
            content = extract_body(response.text)
            if content:
                item.content = content
        return CollectionResult(items=items, artifacts=artifacts)


def extract_body(html: str) -> str | None:
    """Extract article paragraphs from the site-wide content container."""
    tree = HTMLParser(html)
    node = tree.css_first("div.col-12.text span")
    if node is None:
        return None
    return node.text(strip=True) or None
