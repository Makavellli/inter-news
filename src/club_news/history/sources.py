import asyncio
import os
import re
from typing import Protocol
from urllib.parse import urlsplit

import httpx
from selectolax.parser import HTMLParser

from club_news.extraction.normalize_url import normalize_url
from club_news.sources.http import HttpClient
from club_news.sources.inter_official import extract_article_text, parse_next_data

from .base import Data, Studio, digest, now, write


class SearchProvider(Protocol):
    def search(self, query: str, limit: int) -> list[str]: ...


class Search:
    """Configured JSON search gateway, returns only candidates."""

    def __init__(self, cfg: Data):
        self.endpoint = cfg["searchEndpoint"]
        self.token = os.getenv(cfg["searchKeyEnv"])

    def search(self, query: str, limit: int) -> list[str]:
        if not self.endpoint or not self.endpoint.startswith("https://"):
            raise ValueError("SEARCH_UNAVAILABLE 请配置搜索服务或提供资料 URL")
        r = httpx.get(
            self.endpoint,
            params={"q": query, "count": limit},
            headers={"Authorization": "Bearer " + self.token} if self.token else {},
            timeout=20,
        )
        r.raise_for_status()
        return [item["url"] for item in r.json()["results"][:limit]]


def allowed(url: str, cfg: Data) -> Data:
    u = urlsplit(url)
    for site in cfg["sources"]:
        if (
            site["enabled"]
            and u.scheme == "https"
            and u.netloc == urlsplit(site["baseUrl"]).netloc
            and (
                any(u.path.startswith(p) for p in site["paths"])
                or normalize_url(url) in site.get("approvedUrls", [])
            )
            and re.fullmatch(r"/[\w/-]+", u.path)
        ):
            return dict(site)
    raise ValueError("source outside approved catalogue")


def parse(html: str) -> tuple[str, str, str | None]:
    props = (parse_next_data(html) or {}).get("props", {}).get("pageProps", {})
    page = props.get("page") or {}
    if page.get("accessLevel") not in (None, "Free", "free", "public", "FREE", "PUBLIC", 0):
        raise ValueError("restricted page")
    text = extract_article_text(props, page)
    title = page.get("title")
    if not text:
        dom = HTMLParser(html)
        text = "\n".join(n.text(separator=" ", strip=True) for n in dom.css("article p"))
        h = dom.css_first("h1")
        title = h.text(strip=True) if h else None
    if not title or len(text.strip()) < 100:
        raise ValueError("missing article body")
    return title, text.strip(), page.get("date")


async def fetch(
    s: Studio, urls: list[str], limit: int, http: HttpClient | None = None
) -> list[Data]:
    out: list[Data] = []
    client = http or HttpClient(
        max_retries=s.cfg["maxTechnicalAttempts"] - 1,
        min_request_interval=max(site["rateLimit"] for site in s.cfg["sources"]),
    )
    for url in list(dict.fromkeys(map(normalize_url, urls)))[:limit]:
        item: Data = dict(url=url, fetchStatus="FAILED")
        try:
            site = allowed(url, s.cfg)
            s.fetches += 1
            response = await client.get(url)
            final = normalize_url(response.url)
            if allowed(final, s.cfg) != site:
                raise ValueError("unexpected redirect")
            title, text, date = parse(response.text)
            content = digest(text)
            sid = "S" + digest([final, content])[:12]
            ref = f"sources/{sid}.txt"
            write(s.root / ref, text)
            item.update(
                sourceId=sid,
                title=title,
                canonicalUrl=final,
                contentHash=content,
                contentRef=ref,
                sourceKey=site["sourceKey"],
                publisher=site["publisher"],
                language=urlsplit(final).path.split("/")[1],
                sourceType=site["sourceType"],
                independenceGroup=site["group"],
                publishedAt=date,
                fetchStatus="SUCCESS",
            )
        except Exception as e:
            item["error"] = str(e)[:300]
        item["retrievedAt"] = now()
        out.append(item)
    return out


def collect(s: Studio, urls: list[str], limit: int) -> list[Data]:
    return asyncio.run(fetch(s, urls, limit))
