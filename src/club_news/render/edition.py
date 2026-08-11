"""EditionSpec 的确定性 Markdown/HTML 渲染(Phase 11/12)。"""

from __future__ import annotations

import html as html_lib
from typing import Any

from club_news.render.templates import DEFAULT_THEME, TemplateTheme

_MODULE_TITLES = {"headline": "今日头条", "news": "新闻", "brief": "简讯"}


def _theme_css(theme: TemplateTheme) -> str:
    """按模板主题生成 CSS, 只影响视觉不携带事实。"""
    colors = theme.colors
    navy = colors.get("navy", "#0b1e3f")
    blue = colors.get("blue", "#3b82f6")
    gold = colors.get("gold", "#ffd75e")
    bg = colors.get("bg", "#f4f6fb")
    text = colors.get("text", "#1c2430")
    return f"""
:root {{
  --navy: {navy};
  --blue: {blue};
  --gold: {gold};
  --bg: {bg};
  --text: {text};
}}
body {{
  margin: 0;
  background: var(--bg);
  color: var(--text);
  font-family: "Microsoft YaHei", sans-serif;
}}
.brand {{
  background: linear-gradient(135deg, var(--navy), #142a55);
  color: #fff;
  padding: 36px 28px;
}}
.brand h1 {{ margin: 0; font-size: 34px; letter-spacing: 2px; }}
.brand .subtitle {{ margin-top: 6px; opacity: 0.85; }}
main {{ max-width: 760px; margin: 0 auto; padding: 24px; }}
h2 {{
  color: var(--navy);
  border-left: 6px solid var(--blue);
  padding-left: 10px;
}}
article {{
  background: #fff;
  border: 1px solid #e2e8f0;
  border-radius: 8px;
  padding: 18px 20px;
  margin-bottom: 18px;
}}
article .tag {{
  color: var(--gold);
  background: var(--navy);
  border-radius: 4px;
  padding: 1px 6px;
  font-size: 12px;
}}
article .body {{ line-height: 1.75; white-space: pre-wrap; }}
a {{ color: var(--blue); }}
"""


def render_edition_markdown(
    spec: dict[str, Any],
    brand_title: str = DEFAULT_THEME.brand_title,
) -> str:
    """把 EditionSpec 渲染为 Markdown, 空模块不输出。"""
    lines = [
        f"# {brand_title}",
        "",
        f"## 国际米兰每日新闻 · {spec['business_date']}",
        "",
        "---",
        "",
    ]
    for module in spec["modules"]:
        if not module["items"]:
            continue
        lines.append(f"## {_MODULE_TITLES.get(module['module_type'], module['title'])}")
        lines.append("")
        for item in module["items"]:
            label = f" [{item['certainty_label']}]" if item.get("certainty_label") else ""
            lines.append(f"### {item['title']}{label}")
            if item.get("body"):
                lines.append("")
                lines.append(item["body"])
            lines.append("")
            for ref in item.get("source_refs", []):
                lines.append(f"- 来源: [{ref.get('source_name', '')}]({ref.get('url', '')})")
            lines.append("")
        lines.append("---")
        lines.append("")
    return "\n".join(lines).rstrip() + "\n"


def render_edition_html(
    spec: dict[str, Any],
    theme: TemplateTheme | None = None,
) -> str:
    """把 EditionSpec 渲染为自包含 HTML, 空模块不输出, 主题只改视觉。"""
    theme = theme or DEFAULT_THEME
    parts = [
        "<!DOCTYPE html>",
        '<html lang="zh-CN">',
        '<head><meta charset="utf-8">',
        f"<title>{html_lib.escape(theme.brand_title)}</title>",
        f"<style>{_theme_css(theme)}</style>",
        "</head><body>",
        f'<div class="brand"><h1>{html_lib.escape(theme.brand_title)}</h1>',
        f'<div class="subtitle">{html_lib.escape(theme.subtitle)} · '
        f"{html_lib.escape(spec['business_date'])}</div></div><main>",
    ]
    for module in spec["modules"]:
        if not module["items"]:
            continue
        module_title = _MODULE_TITLES.get(module["module_type"], module["title"])
        parts.append(f"<h2>{html_lib.escape(module_title)}</h2>")
        for item in module["items"]:
            parts.append("<article>")
            tag = (
                f'<span class="tag">{html_lib.escape(item["certainty_label"])}</span>'
                if item.get("certainty_label")
                else ""
            )
            parts.append(f"<h3>{html_lib.escape(item['title'])} {tag}</h3>")
            if item.get("body"):
                parts.append(f'<div class="body">{html_lib.escape(item["body"])}</div>')
            for ref in item.get("source_refs", []):
                parts.append(
                    f'<p>来源: <a href="{html_lib.escape(ref.get("url", ""))}">'
                    f"{html_lib.escape(ref.get('source_name', ''))}</a></p>"
                )
            parts.append("</article>")
    parts.append("</main></body></html>")
    return "\n".join(parts)
