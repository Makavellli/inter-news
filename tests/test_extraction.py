"""URL normalization, text normalization and datetime parsing tests."""

from __future__ import annotations

from datetime import UTC, datetime

from club_news.extraction.normalize_text import content_hash, normalize_text
from club_news.extraction.normalize_url import normalize_url
from club_news.extraction.time import parse_datetime


def test_normalize_url_strips_tracking_and_fragment() -> None:
    url = "HTTPS://www.Example.com:443/news/story?utm_source=rss&utm_medium=feed&b=2&a=1#frag"

    assert normalize_url(url) == "https://www.example.com/news/story?a=1&b=2"


def test_normalize_url_keeps_non_default_port() -> None:
    assert normalize_url("http://example.com:8080/path") == "http://example.com:8080/path"


def test_normalize_url_accepts_custom_tracking_params() -> None:
    url = "https://example.com/story?utm_source=rss&ref=home&keep=1"

    assert (
        normalize_url(url, tracking_params={"utm_source", "ref"})
        == "https://example.com/story?keep=1"
    )


def test_normalize_text_collapses_whitespace_and_crlf() -> None:
    raw = "  Line one\r\nLine\u00a0two   \n\n\nLine three  "

    assert normalize_text(raw) == "Line one\nLine two\n\nLine three"


def test_content_hash_is_stable() -> None:
    assert content_hash("same") == content_hash("same")
    assert content_hash("same") != content_hash("different")


def test_parse_datetime_rfc822() -> None:
    parsed = parse_datetime("Mon, 10 Aug 2026 12:39:01 +0200")

    assert parsed is not None
    assert parsed == datetime(2026, 8, 10, 10, 39, 1, tzinfo=UTC)


def test_parse_datetime_iso_with_z() -> None:
    parsed = parse_datetime("2026-08-10T10:00:00.000Z")

    assert parsed is not None
    assert parsed == datetime(2026, 8, 10, 10, 0, tzinfo=UTC)


def test_parse_datetime_invalid_returns_none() -> None:
    assert parse_datetime("not a date") is None
    assert parse_datetime(None) is None
