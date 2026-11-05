# 中文业务说明: FCInterNews 适配器, RSS 列表 + 详情正文。

"""FCInterNews adapter: RSS list plus detail page body extraction."""

from __future__ import annotations

import json
from datetime import datetime
from typing import Any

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
            metadata = extract_article_metadata(response.text, item.url)
            if metadata.get("authors"):
                item.author = ", ".join(author["name"] for author in metadata["authors"])
            item.data = {**item.data, "publisher_name": source.name, **metadata}
        return CollectionResult(items=items, artifacts=artifacts)


def extract_body(html: str) -> str | None:
    """Extract article paragraphs from the site-wide content container."""
    tree = HTMLParser(html)
    node = tree.css_first("div.col-12.text span")
    if node is None:
        return None
    return node.text(strip=True) or None


def extract_article_metadata(html: str, url: str) -> dict[str, Any]:
    """只读取当前文章的结构化署名, 不把相关推荐作者当作本文作者。"""
    tree = HTMLParser(html)
    for script in tree.css('script[type="application/ld+json"]'):
        try:
            value = json.loads(script.text())
        except (ValueError, TypeError):
            continue
        nodes = value if isinstance(value, list) else [value]
        for node in nodes:
            if isinstance(node, dict) and isinstance(node.get("@graph"), list):
                nodes.extend(node["@graph"])
            if not isinstance(node, dict):
                continue
            kinds = node.get("@type", [])
            if isinstance(kinds, str):
                kinds = [kinds]
            if "NewsArticle" not in kinds or node.get("url", url) != url:
                continue
            authors = node.get("author", [])
            if isinstance(authors, dict):
                authors = [authors]
            credits = (
                [
                    {"name": author["name"].strip(), "role": author.get("jobTitle", "")}
                    for author in authors
                    if isinstance(author, dict)
                    and isinstance(author.get("name"), str)
                    and author["name"].strip()
                ]
                if isinstance(authors, list)
                else []
            )
            return {"authors": credits, "article_section": node.get("articleSection", "")}
    return {}
