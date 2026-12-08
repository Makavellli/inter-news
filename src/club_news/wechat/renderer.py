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


def render_body_html(
    body: str | None, *, font_size: float = 16, media: list[dict[str, str]] | None = None
) -> str:
    """保留纯文本的显式换行, 避免采访和赛程单换行被拼成一整段。"""
    if not body:
        return "".join(_body_image_html(image) for image in media or [])
    paragraphs = re.split(r"\n+", body.replace("\r\n", "\n").replace("\r", "\n").strip())
    anchors: dict[int, list[dict[str, str]]] = {}
    remaining: list[dict[str, str]] = []
    for image in media or []:
        date = image.get("anchor_date", "")
        targets: list[int] = []
        if re.fullmatch(r"\d{4}-\d{2}-\d{2}", date):
            year, month, day = (int(value) for value in date.split("-"))
            pattern = rf"^\s*(?:[^\d]{{0,25}})?{year}年\s*{month}月\s*{day}日"
            targets = [i for i, text in enumerate(paragraphs) if re.search(pattern, text)]
        elif image.get("anchor_text"):
            targets = [
                i
                for i, text in enumerate(paragraphs)
                if text.strip().startswith(image["anchor_text"])
            ]
        if len(targets) == 1:
            anchors.setdefault(targets[0], []).append(image)
        else:
            # 无可靠段落对应时保留原顺序放文末, 不猜测图文归属。
            remaining.append(image)
    parts: list[str] = []
    for index, paragraph in enumerate(paragraphs):
        paragraph = paragraph.strip()
        if not paragraph:
            continue
        parts.append(
            f'<p style="margin:0 0 16px 0;font-size:{font_size:g}px;line-height:1.9;color:#273142;'
            'letter-spacing:0.12px;text-align:justify;">'
            f"{_escape(paragraph)}</p>"
        )
        parts.extend(_body_image_html(image) for image in anchors.get(index, []))
    parts.extend(_body_image_html(image) for image in remaining)
    return "".join(parts)


def body_media_layout(body: str, media: list[dict[str, str]]) -> list[tuple[int, str]]:
    """对照实际渲染后的图片身份和前置段落数, 不限制图片之后的正文分段。"""
    paragraphs = 0
    layout: list[tuple[int, str]] = []
    for token in re.findall(r"<p\b|<img\b[^>]*>", render_body_html(body, media=media)):
        if token == "<p":
            paragraphs += 1
        else:
            layout.append((paragraphs, token))
    return layout


def _body_image_html(image: dict[str, str]) -> str:
    url = image.get("url", "")
    if not url.startswith("https://"):
        raise ValueError("正文配图只允许HTTPS URL")
    caption = image.get("caption", "").strip()
    label = caption or image.get("anchor_text", "")
    caption_html = (
        '<p style="margin:6px 0 0;font-size:13px;line-height:1.5;color:#586274;">'
        f"{_escape(caption)}</p>"
        if caption
        else ""
    )
    return (
        '<section style="margin:16px 0 18px;">'
        f'<img src="{_escape(url)}" alt="{_escape(label)}" '
        'style="width:100%;height:auto;display:block;border-radius:10px;" />'
        f"{caption_html}</section>"
    )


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
    divider_block = _extract_divider_block(article_template)
    rendered_parts: list[str] = []
    for position, article in enumerate(articles):
        block = article_template
        if divider_block and position == len(articles) - 1:
            block = block.replace(divider_block, "")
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


def _extract_divider_block(article_template: str) -> str:
    """模板可标记仅在两条新闻之间显示的装饰, 末条不输出。"""
    start_marker = "<!-- article divider -->"
    end_marker = "<!-- end article divider -->"
    start = article_template.find(start_marker)
    if start < 0:
        return ""
    end = article_template.find(end_marker, start + len(start_marker))
    if end < 0:
        raise ValueError("公众号模板缺少 article divider 结束标记")
    return article_template[start : end + len(end_marker)]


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
