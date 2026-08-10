"""HTML story cards (1080x1440 aspect); PNG requires optional Playwright."""

from __future__ import annotations

import html
from pathlib import Path
from typing import Any

_CARD_STYLE = (
    "width:1080px;height:1440px;box-sizing:border-box;padding:64px;"
    "background:#0b1e3f;color:#ffffff;font-family:sans-serif;display:flex;"
    "flex-direction:column;justify-content:space-between;"
)


def render_card_html(item: dict[str, Any], index: int) -> str:
    return (
        '<!DOCTYPE html><html lang="zh-CN"><head><meta charset="utf-8">'
        "<title>Story card</title></head><body>"
        f'<div style="{_CARD_STYLE}">'
        f'<div style="font-size:48px;opacity:0.7">{index:02d}</div>'
        f'<h1 style="font-size:72px;line-height:1.2">{html.escape(item["title"])}</h1>'
        '<div style="font-size:40px">'
        + "".join(
            f'<p>来源: <a style="color:#ffd75e" href="{html.escape(source["url"])}">'
            f"{html.escape(source['source_name'])}</a></p>"
            for source in item.get("sources", [])
        )
        + "</div></div></body></html>"
    )


def render_cards(report: dict[str, Any], out_dir: Path) -> list[Path]:
    """Write one HTML card per headline item; returns written paths."""
    out_dir.mkdir(parents=True, exist_ok=True)
    paths: list[Path] = []
    items = report.get("sections", {}).get("headline", [])
    for index, item in enumerate(items, start=1):
        path = out_dir / f"{index:02d}-headline.html"
        path.write_text(render_card_html(item, index), encoding="utf-8")
        paths.append(path)
    return paths
