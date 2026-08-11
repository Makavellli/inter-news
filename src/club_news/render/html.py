"""每日日报 HTML 渲染(国际米兰黑蓝主题, 自包含样式, 含正文与附加信息)。"""

from __future__ import annotations

import html
from typing import Any

_SECTION_TITLES = {"headline": "今日头条", "news": "新闻", "brief": "简讯"}

_THEME_CSS = """
:root {
  --navy: #0b1e3f;
  --blue: #3b82f6;
  --gold: #ffd75e;
  --bg: #f4f6fb;
  --text: #1c2430;
}
body {
  margin: 0;
  background: var(--bg);
  color: var(--text);
  font-family: "Microsoft YaHei", sans-serif;
}
.brand {
  background: linear-gradient(135deg, var(--navy), #142a55);
  color: #fff;
  padding: 36px 28px;
}
.brand h1 { margin: 0; font-size: 34px; letter-spacing: 2px; }
.brand .date { opacity: 0.85; margin-top: 6px; }
main { max-width: 760px; margin: 0 auto; padding: 24px; }
h2 {
  color: var(--navy);
  border-left: 6px solid var(--blue);
  padding-left: 10px;
}
article {
  background: #fff;
  border: 1px solid #e2e8f0;
  border-radius: 8px;
  padding: 18px 20px;
  margin-bottom: 18px;
}
article h3 { color: var(--navy); margin: 0 0 8px; }
article .meta { color: #64748b; font-size: 13px; margin-bottom: 10px; }
article .tag {
  color: var(--gold);
  background: var(--navy);
  border-radius: 4px;
  padding: 1px 6px;
  font-size: 12px;
}
article img { max-width: 100%; border-radius: 8px; margin: 10px 0; }
article .body { line-height: 1.75; white-space: pre-wrap; }
a { color: var(--blue); }
"""


def render_html(report: dict[str, Any]) -> str:
    """把结构化日报渲染为自包含 HTML, 空栏目不输出。"""
    parts = [
        "<!DOCTYPE html>",
        '<html lang="zh-CN">',
        '<head><meta charset="utf-8">',
        "<title>INTER DAILY</title>",
        f"<style>{_THEME_CSS}</style>",
        "</head><body>",
        '<div class="brand">',
        "<h1>INTER DAILY</h1>",
        f'<div class="date">国际米兰每日新闻 · {html.escape(report["report_date"])}</div>',
        "</div><main>",
    ]
    for section_key, items in report["sections"].items():
        if not items:
            continue
        parts.append(f"<h2>{html.escape(_SECTION_TITLES.get(section_key, section_key))}</h2>")
        for item in items:
            parts.append("<article>")
            tags = []
            if item.get("qualifier"):
                tags.append('<span class="tag">单一来源</span>')
            if item.get("delta") == "new":
                tags.append('<span class="tag">新</span>')
            parts.append(f"<h3>{html.escape(item['title'])} {' '.join(tags)}</h3>")
            meta = []
            if item.get("published_at"):
                meta.append(f"发布时间: {html.escape(item['published_at'][:16])}")
            if item.get("category"):
                meta.append(f"分类: {html.escape(item['category'])}")
            if item.get("translation_status"):
                meta.append(f"翻译: {html.escape(item['translation_status'])}")
            if item.get("fact_count") is not None:
                meta.append(f"事实引用: {item['fact_count']}")
            if meta:
                parts.append(f'<div class="meta">{" · ".join(meta)}</div>')
            if item.get("image_url"):
                parts.append(
                    f'<img src="{html.escape(item["image_url"])}" alt="配图" loading="lazy">'
                )
            if item.get("summary"):
                parts.append(f"<p>{html.escape(item['summary'])}</p>")
            if item.get("body"):
                parts.append(f'<div class="body">{html.escape(item["body"])}</div>')
            for source in item.get("sources", []):
                parts.append(
                    f'<p>来源: <a href="{html.escape(source["url"])}">'
                    f"{html.escape(source['source_name'])}</a></p>"
                )
            parts.append("</article>")
    parts.append("</main></body></html>")
    return "\n".join(parts)
