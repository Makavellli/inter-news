"""微信公众号编辑器的样式子集清洗。

微信编辑器对复制粘贴的 HTML 只保留有限内联样式:
渐变/阴影/flex/grid/定位/动画等会被丢弃或渲染异常, 导致版式变乱。
本模块把渲染好的草稿 HTML 转换为「微信安全版」: 保留表格、内联颜色、
圆角、字距等微信支持的能力, 用纯色替换渐变, 移除阴影与弹性布局。
仅供人工复制粘贴场景; API 推送仍使用完整模板 HTML。
"""

from __future__ import annotations

import re

_GRADIENT_RE = re.compile(r"(?:repeating-)?(?:linear|radial)-gradient\s*\([^)]*\)", re.IGNORECASE)
_HEX_RE = re.compile(r"#[0-9a-fA-F]{3,8}\b")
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
    text = _GRADIENT_RE.sub(_solid_from_gradient, html)
    for prop in _UNSUPPORTED_PROPERTY:
        text = re.sub(rf"{prop}:\s*[^;\"']+;?", "", text, flags=re.IGNORECASE)
    text = _FLEX_DISPLAY_RE.sub("", text)
    text = _POSITION_RE.sub("", text)
    return text


def _solid_from_gradient(match: re.Match[str]) -> str:
    """把渐变整体替换为第一个色值(纯色), 保证微信下至少呈现品牌主色。"""
    colors = _HEX_RE.findall(match.group(0))
    return colors[0] if colors else "#000000"
