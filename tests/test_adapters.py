"""Offline adapter tests using HTTP fixtures."""

from __future__ import annotations

import asyncio
import json
from collections.abc import Callable
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import httpx
import pytest
from pydantic import HttpUrl

from club_news.config.models import SourceConfig
from club_news.sources import build_default_registry
from club_news.sources.fcinternews import FCInterNewsSourceAdapter, extract_article_metadata
from club_news.sources.http import HttpClient
from club_news.sources.inter_official import InterOfficialSourceAdapter
from club_news.sources.registry import SourceAdapterNotFound, SourceRegistry
from club_news.sources.rss import RSSSourceAdapter

FIXTURES = Path(__file__).resolve().parents[1] / "tests" / "fixtures"
NOW = datetime(2026, 8, 10, 12, 0, tzinfo=UTC)


def _read(name: str) -> str:
    return (FIXTURES / name).read_text(encoding="utf-8")


def _run(coro: Any) -> Any:
    return asyncio.run(coro)


Handler = Callable[[httpx.Request], httpx.Response]


def _http(handler: Handler) -> HttpClient:
    return HttpClient(transport=httpx.MockTransport(handler), max_retries=0)


def test_rss_adapter_parses_and_filters_by_since() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(
            200,
            text=_read("rss_fcinternews.xml"),
            headers={"content-type": "application/rss+xml; charset=UTF-8"},
        )

    source = SourceConfig(
        id="fcinternews",
        club_id="inter",
        name="FCInterNews",
        type="rss",
        feed_url=HttpUrl("https://www.fcinternews.it/rss/"),
        language="it",
        enabled=True,
    )
    result = _run(RSSSourceAdapter().collect(source, NOW - timedelta(hours=30), _http(handler)))

    assert len(result.items) == 2  # recent + no-date item
    recent = next(item for item in result.items if "101" in (item.external_id or ""))
    assert recent.title == "Inter target confirmed: first item"
    assert recent.published_at is not None
    assert recent.published_at.tzinfo is not None
    assert recent.image_url == "https://example.com/image1.jpg"
    assert recent.language == "it"
    no_date = next(item for item in result.items if "99" in (item.external_id or ""))
    assert no_date.published_at is None
    assert all("100" not in (item.external_id or "") for item in result.items)


@pytest.mark.parametrize("include_detail", [True, False])
def test_rss_embedded_body_and_author(include_detail: bool) -> None:
    requests: list[str] = []

    def handler(request: httpx.Request) -> httpx.Response:
        requests.append(str(request.url))
        return httpx.Response(
            200,
            text=_read("rss_wordpress.xml"),
            headers={"content-type": "application/rss+xml; charset=UTF-8"},
        )

    source = SourceConfig(
        id="football_italia",
        club_id="inter",
        name="Football Italia",
        type="rss",
        feed_url=HttpUrl("https://example.com/inter/feed/"),
    )
    source.fetch.include_detail = include_detail
    result = _run(
        build_default_registry()
        .resolve(source)
        .collect(source, NOW - timedelta(hours=30), _http(handler))
    )
    assert requests == ["https://example.com/inter/feed/"]
    assert len(result.items) == 1
    item = result.items[0]
    assert item.external_id == "post-101"
    assert item.published_at == datetime(2026, 8, 10, 10, tzinfo=UTC)
    assert item.author == "Example Reporter"
    assert item.data["publisher_name"] == "Football Italia"
    assert item.data["authors"] == [{"name": "Example Reporter", "role": ""}]
    assert item.summary == "Short summary only."
    if include_detail:
        assert item.content == (
            "Inter follow an original report with interest.\n\nMore details\n\n"
            "The second paragraph preserves all details.\nA separate line follows.\n\n"
            "First point\n\nSecond point"
        )
        assert item.image_url == "https://example.com/images/inter.jpg"
    else:
        assert item.content is None
        assert item.image_url is None


@pytest.mark.parametrize(
    "page",
    [
        None,
        {},
        {"nowTrending": None},
        {"nowTrending": {}},
        {"nowTrending": {"articlesCollection": None}},
        {"nowTrending": {"articlesCollection": {"items": None}}},
    ],
)
def test_inter_official_adapter_list_and_detail(page: dict[str, Any] | None) -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        if str(request.url) == "https://www.inter.it/en/news":
            html = _read("inter_list.html").replace(
                '"pageProps":{', f'"pageProps":{{"page":{json.dumps(page)},', 1
            )
            return httpx.Response(200, text=html)
        return httpx.Response(200, text=_read("inter_detail.html"))

    source = SourceConfig(
        id="inter_official_news",
        club_id="inter",
        name="Inter Official Website",
        type="webpage",
        homepage=HttpUrl("https://www.inter.it/en/news"),
        enabled=True,
    )
    result = _run(
        InterOfficialSourceAdapter().collect(source, NOW - timedelta(hours=30), _http(handler))
    )

    assert len(result.items) == 1
    item = result.items[0]
    assert item.title == "Inter vs Real Betis friendly"
    assert item.external_id == "news-carousel-1"
    assert item.content == "The friendly will be played in Bari on 15 August."
    assert item.category == "Team"
    assert item.canonical_url == (
        "https://www.inter.it/en/news/inter-vs-real-betis-friendly-15-august-2026"
    )
    assert len(result.artifacts) == 2  # list page + one detail page


def test_fcinternews_adapter_list_and_detail() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        if str(request.url) == "https://www.fcinternews.it/rss/":
            return httpx.Response(
                200,
                text=_read("rss_fcinternews.xml"),
                headers={"content-type": "application/rss+xml; charset=UTF-8"},
            )
        return httpx.Response(200, text=_read("fcinternews_detail.html"))

    source = SourceConfig(
        id="fcinternews",
        club_id="inter",
        name="FCInterNews",
        type="rss",
        feed_url=HttpUrl("https://www.fcinternews.it/rss/"),
        language="it",
        enabled=True,
    )
    result = _run(
        FCInterNewsSourceAdapter().collect(source, NOW - timedelta(hours=30), _http(handler))
    )

    assert len(result.items) == 2
    assert all(
        "Second paragraph confirms the transfer target." in (item.content or "")
        for item in result.items
    )
    assert all(item.language == "it" for item in result.items)


def test_article_credit_uses_current_article_not_related_author() -> None:
    import json

    url = "https://example.com/editorial"
    data = {
        "@graph": [
            {"@type": "Person", "name": "Unrelated Author"},
            {
                "@type": "NewsArticle",
                "url": "https://example.com/other",
                "author": {"name": "Other"},
            },
            {
                "@type": "NewsArticle",
                "url": url,
                "articleSection": "Editoriale",
                "author": {"name": "Mattia Zangari", "jobTitle": "Giornalista"},
            },
        ]
    }
    html = '<script type="application/ld+json">invalid</script>'
    html += f'<script type="application/ld+json">{json.dumps(data)}</script>'
    assert extract_article_metadata(html, url) == {
        "authors": [{"name": "Mattia Zangari", "role": "Giornalista"}],
        "article_section": "Editoriale",
    }
    assert extract_article_metadata("<a>Unrelated Author</a>", url) == {}


def test_registry_resolves_adapters() -> None:
    registry = SourceRegistry(
        [InterOfficialSourceAdapter(), FCInterNewsSourceAdapter(), RSSSourceAdapter()]
    )

    fci = SourceConfig(id="fcinternews", club_id="inter", name="FCInterNews", type="rss")
    inter = SourceConfig(id="inter_official_news", club_id="inter", name="Inter", type="webpage")
    assert isinstance(registry.resolve(fci), FCInterNewsSourceAdapter)
    assert isinstance(registry.resolve(inter), InterOfficialSourceAdapter)

    unknown = SourceConfig(id="x", club_id="inter", name="X", type="social")
    with pytest.raises(SourceAdapterNotFound):
        registry.resolve(unknown)
