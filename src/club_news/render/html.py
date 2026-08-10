"""Safe, deterministic HTML rendering of a daily report."""

from __future__ import annotations

import html
from typing import Any

_SECTION_TITLES = {"headline": "今日头条", "news": "新闻", "brief": "简讯"}


def render_html(report: dict[str, Any]) -> str:
    parts = [
        "<!DOCTYPE html>",
        '<html lang="zh-CN">',
        '<head><meta charset="utf-8"><title>',
        html.escape(f"国际米兰每日新闻 {report['report_date']}"),
        "</title></head>",
        "<body>",
        f"<h1>国际米兰每日新闻 {html.escape(report['report_date'])}</h1>",
    ]
    for section_key, items in report["sections"].items():
        if not items:
            continue
        parts.append(f"<h2>{html.escape(_SECTION_TITLES.get(section_key, section_key))}</h2>")
        for item in items:
            parts.append("<article>")
            parts.append(f"<h3>{html.escape(item['title'])}</h3>")
            if item.get("summary"):
                parts.append(f"<p>{html.escape(item['summary'])}</p>")
            for source in item.get("sources", []):
                parts.append(
                    f'<p>来源: <a href="{html.escape(source["url"])}">'
                    f"{html.escape(source['source_name'])}</a></p>"
                )
            parts.append("</article>")
    parts.append("</body></html>")
    return "\n".join(parts)
