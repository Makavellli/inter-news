"""梅阿查信使公众号模板的确定性渲染。

模板只负责视觉表达, 本模块只替换占位符, 不新增或改写事实。
"""

from __future__ import annotations

import html
import re
from typing import Any

ArticleData = dict[str, str]


def render_wechat_draft_html(
    template: str,
    *,
    issue_title: str,
    issue_date: str,
    issue_no: str,
    issue_intro: str,
    issue_points: list[str],
    articles: list[ArticleData],
) -> str:
    """渲染模板为公众号草稿箱可识别的 HTML 字符串。"""
    text = _render_points(template, issue_points)
    text = _render_articles(text, articles)
    return _replace_all(
        text,
        {
            "{{ issue_title }}": _escape(issue_title),
            "{{ issue_date }}": _escape(issue_date),
            "{{ issue_no }}": _escape(issue_no),
            "{{ issue_intro }}": _escape(issue_intro),
        },
    )


def render_body_html(body: str | None) -> str:
    """把纯文本正文渲染为公众号正文段落, 保留空行分段。"""
    if not body:
        return ""
    paragraphs = re.split(r"\n\s*\n", body.strip())
    parts: list[str] = []
    for paragraph in paragraphs:
        paragraph = re.sub(r"\s*\n\s*", " ", paragraph).strip()
        if not paragraph:
            continue
        parts.append(
            '<p style="margin:0 0 16px 0;font-size:16px;line-height:1.9;color:#273142;'
            'letter-spacing:0.12px;text-align:justify;">'
            f"{_escape(paragraph)}</p>"
        )
    return "".join(parts)


def _render_points(template: str, points: list[str]) -> str:
    marker = "<!-- 循环 issue_points -->"
    start = template.index(marker)
    marker_end = start + len(marker)
    line_start = template.find("\n", marker_end)
    if line_start < 0:
        raise ValueError("公众号模板缺少 issue_points 行")
    point_line_start = line_start + 1
    point_line_end = template.find("\n", point_line_start)
    if point_line_end < 0:
        point_line_end = len(template)
    point_template = template[point_line_start:point_line_end]
    rendered = "".join(
        point_template.replace("{{ point_item }}", _escape(point)) for point in points
    )
    return template[:start] + rendered + template[point_line_end:]


def _render_articles(template: str, articles: list[ArticleData]) -> str:
    start_marker = "<!-- 循环 articles -->"
    end_marker = "<!-- end articles -->"
    start = template.index(start_marker)
    block_start = start + len(start_marker)
    end = template.index(end_marker, block_start)
    article_template = template[block_start:end]
    image_block = _extract_image_block(article_template)
    rendered_parts: list[str] = []
    for article in articles:
        block = article_template
        image_url = article.get("image_url", "")
        if not image_url and image_block:
            block = block.replace(image_block, "")
        values = {
            "{{ article_index }}": _escape(article.get("index", "")),
            "{{ article_category }}": _escape(article.get("category", "")),
            "{{ article_title_size }}": _escape(article.get("title_size", "20")),
            "{{ article_title }}": _escape(article.get("title", "")),
            "{{ article_meta_formatted }}": _escape(article.get("meta_formatted", "")),
            "{{ article_image_wechat_url }}": _escape(image_url),
            "{{ article_body_html }}": article.get("body_html", ""),
            "{{ article_source_url }}": _escape(article.get("source_url", "")),
            "{{ article_source_name }}": _escape(article.get("source_name", "")),
        }
        rendered_parts.append(_replace_all(block, values))
    return template[:start] + "".join(rendered_parts) + template[end + len(end_marker) :]


def _extract_image_block(article_template: str) -> str:
    start = article_template.find('<section style="margin:16px 0 18px;">')
    if start < 0:
        return ""
    end = article_template.find("</section>", start)
    if end < 0:
        return ""
    return article_template[start : end + len("</section>")]


def _escape(value: Any) -> str:
    return html.escape("" if value is None else str(value), quote=True)


def _replace_all(text: str, replacements: dict[str, str]) -> str:
    for old, new in replacements.items():
        text = text.replace(old, new)
    return text
