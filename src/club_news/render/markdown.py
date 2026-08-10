"""每日日报 Markdown 渲染(国际米兰黑蓝主题)。"""

from __future__ import annotations

from typing import Any

_SECTION_TITLES = {"headline": "今日头条", "news": "新闻", "brief": "简讯"}


def render_markdown(report: dict[str, Any]) -> str:
    """把结构化日报渲染为 Markdown: 顶部品牌头 + 栏目, 空栏目不输出。"""
    lines = [
        "# INTER DAILY",
        "",
        f"## 国际米兰每日新闻 · {report['report_date']}",
        "",
        "---",
        "",
    ]
    sections = report["sections"]
    for section_key, items in sections.items():
        if not items:
            continue
        lines.append(f"## {_SECTION_TITLES.get(section_key, section_key)}")
        lines.append("")
        for item in items:
            qualifier = " [单一来源]" if item.get("qualifier") else ""
            delta = {"new": " [新]", "updated": " [更新]"}.get(item.get("delta", ""), "")
            lines.append(f"### {item['title']}{delta}{qualifier}")
            if item.get("summary"):
                lines.append("")
                lines.append(item["summary"])
            lines.append("")
            for source in item.get("sources", []):
                lines.append(f"- 来源: [{source['source_name']}]({source['url']})")
            lines.append("")
        lines.append("---")
        lines.append("")
    return "\n".join(lines).rstrip() + "\n"
