"""每日日报 Markdown 渲染(国际米兰黑蓝主题, 含正文与附加信息)。"""

from __future__ import annotations

from typing import Any

_SECTION_TITLES = {"headline": "今日头条", "news": "新闻", "brief": "简讯"}


def render_markdown(report: dict[str, Any]) -> str:
    """把结构化日报渲染为 Markdown: 品牌头 + 栏目, 空栏目不输出。"""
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
            meta = []
            if item.get("published_at"):
                meta.append(f"发布时间: {item['published_at'][:16]}")
            if item.get("category"):
                meta.append(f"分类: {item['category']}")
            if item.get("translation_status"):
                meta.append(f"翻译: {item['translation_status']}")
            if item.get("fact_count") is not None:
                meta.append(f"事实引用: {item['fact_count']}")
            if meta:
                lines.append("")
                lines.append(" | ".join(meta))
            if item.get("image_url"):
                lines.append("")
                lines.append(f"![配图]({item['image_url']})")
            if item.get("summary"):
                lines.append("")
                lines.append(item["summary"])
            if item.get("body"):
                lines.append("")
                lines.append("## 正文")
                lines.append("")
                lines.append(item["body"])
            lines.append("")
            for source in item.get("sources", []):
                lines.append(f"- 来源: [{source['source_name']}]({source['url']})")
            lines.append("")
        lines.append("---")
        lines.append("")
    return "\n".join(lines).rstrip() + "\n"
