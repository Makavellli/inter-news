"""微信公众号编辑器的样式子集清洗。

微信编辑器对复制粘贴的 HTML 只保留有限内联样式:
渐变/阴影/flex/grid/定位/动画等会被丢弃或渲染异常, 导致版式变乱。
本模块把渲染好的草稿 HTML 转换为「微信安全版」: 保留表格、内联颜色、
圆角、字距等微信支持的能力, 用纯色替换渐变, 移除阴影与弹性布局。
人工复制粘贴与 API 推送共用此转换, 只修改 style 属性, 保留正文/证据链接。
"""

from __future__ import annotations

import re

_GRADIENT_START_RE = re.compile(r"(?:repeating-)?(?:linear|radial)-gradient\s*\(", re.IGNORECASE)
_HEX_RE = re.compile(r"#[0-9a-fA-F]{3,8}\b")
_RGB_RE = re.compile(r"rgba?\([^)]*\)", re.IGNORECASE)
_UNSUPPORTED_PROPERTY = (
    "box-shadow",
    "text-shadow",
    "filter",
    "backdrop-filter",
    "transform",
    "transition",
    "animation",
    "float",
    "z-index",
)
_FLEX_DISPLAY_RE = re.compile(r"display:\s*(flex|grid|inline-flex)\s*;?", re.IGNORECASE)
_POSITION_RE = re.compile(r"position:\s*(absolute|fixed|sticky)\s*;?", re.IGNORECASE)


def sanitize_wechat_html(html: str) -> str:
    """把草稿 HTML 转为微信编辑器粘贴友好的子集。"""
    return re.sub(r"\bstyle\s*=\s*([\"'])(.*?)\1", _sanitize_style, html, flags=re.DOTALL | re.I)


def _sanitize_style(match: re.Match[str]) -> str:
    text = _replace_gradients(match.group(2))
    for prop in _UNSUPPORTED_PROPERTY:
        text = re.sub(rf"{prop}:\s*[^;\"']+;?", "", text, flags=re.IGNORECASE)
    text = _FLEX_DISPLAY_RE.sub("", text)
    text = _POSITION_RE.sub("", text)
    return f"style={match.group(1)}{text}{match.group(1)}"


def _replace_gradients(style: str) -> str:
    """按括号深度消费整个渐变, 避免 rgba() 内嵌括号留下非法 CSS。"""
    while match := _GRADIENT_START_RE.search(style):
        end = match.end()
        depth = 1
        while end < len(style) and depth:
            if style[end] == "(":
                depth += 1
            elif style[end] == ")":
                depth -= 1
            end += 1
        gradient = style[match.start() : end]
        colors = _HEX_RE.findall(gradient)
        rgb_colors = _RGB_RE.findall(gradient)
        solid = colors[0] if colors else "#000000"
        if not colors:
            for color in rgb_colors:
                if color.lower().startswith("rgba"):
                    alpha = color.rsplit(",", 1)[-1].rstrip(")").strip()
                    if alpha in ("0", "0.0"):
                        continue
                solid = color
                break
        style = style[: match.start()] + solid + style[end:]
    return style
