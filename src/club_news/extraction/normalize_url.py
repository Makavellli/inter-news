"""URL normalization used for canonical keys and deduplication."""

from __future__ import annotations

from urllib.parse import parse_qsl, urlencode, urlparse

TRACKING_PARAMS = {
    "fbclid",
    "gclid",
    "utm_campaign",
    "utm_content",
    "utm_medium",
    "utm_source",
    "utm_term",
    "ref",
    "ref_src",
}


def normalize_url(url: str, tracking_params: set[str] | None = None) -> str:
    """Normalize scheme/host/case, drop fragments and tracking params."""
    parsed = urlparse(url)
    scheme = parsed.scheme.lower()
    host = (parsed.hostname or "").lower()
    port = parsed.port
    netloc = host
    default_port = 443 if scheme == "https" else 80 if scheme == "http" else None
    if port is not None and port != default_port:
        netloc = f"{host}:{port}"

    query_items = [
        (key, value)
        for key, value in parse_qsl(parsed.query, keep_blank_values=True)
        if key.lower() not in (tracking_params or TRACKING_PARAMS)
    ]
    query = urlencode(sorted(query_items))

    path = parsed.path or "/"
    normalized = f"{scheme}://{netloc}{path}"
    if query:
        normalized = f"{normalized}?{query}"
    return normalized
