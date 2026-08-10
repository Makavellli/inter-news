"""Deterministic Markdown rendering of a daily report."""

from __future__ import annotations

from typing import Any


def render_markdown(report: dict[str, Any]) -> str:
    lines = [
        f"# 国际米兰每日新闻 {report['report_date']}",
        "",
    ]
    sections = report["sections"]
    for section_key, items in sections.items():
        if not items:
            continue
        title = {"headline": "今日头条", "news": "新闻", "brief": "简讯"}.get(
            section_key, section_key
        )
        lines.append(f"## {title}")
        lines.append("")
        for item in items:
            qualifier = "[单一来源]" if item.get("qualifier") else ""
            delta = {"new": " [新]", "updated": " [更新]"}.get(item.get("delta", ""), "")
            lines.append(f"### {item['title']}{delta}{qualifier}")
            if item.get("summary"):
                lines.append("")
                lines.append(item["summary"])
            lines.append("")
            for source in item.get("sources", []):
                lines.append(f"- 来源: [{source['source_name']}]({source['url']})")
            lines.append("")
        lines.append("")
    return "\n".join(lines).rstrip() + "\n"
