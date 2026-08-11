"""渲染模板注册表: 模板只决定表达, 不携带任何事实。"""

from __future__ import annotations

from dataclasses import dataclass, field

from club_news.config.models import RenderTemplateConfig

DEFAULT_TEMPLATE = "daily-clean"


@dataclass(frozen=True)
class TemplateTheme:
    """模板视觉主题: 品牌标题、副标题与配色。"""

    brand_title: str
    subtitle: str
    colors: dict[str, str] = field(default_factory=dict)


DEFAULT_THEME = TemplateTheme(
    brand_title="INTER DAILY",
    subtitle="国际米兰每日新闻",
    colors={
        "navy": "#0b1e3f",
        "blue": "#3b82f6",
        "gold": "#ffd75e",
        "bg": "#f4f6fb",
        "text": "#1c2430",
    },
)

NAVY_THEME = TemplateTheme(
    brand_title="FORZA INTER",
    subtitle="国际米兰新闻速递",
    colors={
        "navy": "#001028",
        "blue": "#0047ab",
        "gold": "#c9a227",
        "bg": "#0b1220",
        "text": "#e8ecf4",
    },
)

_BUILTIN_THEMES: dict[str, TemplateTheme] = {
    "daily-clean": DEFAULT_THEME,
    "inter-navy": NAVY_THEME,
}


def resolve_template_theme(
    template_id: str,
    templates: list[RenderTemplateConfig] | None = None,
) -> TemplateTheme:
    """按模板 ID 解析主题: 配置优先, 未提供配置时回退内置主题。"""
    if templates:
        for template in templates:
            if template.id == template_id:
                return TemplateTheme(
                    brand_title=template.theme.brand_title,
                    subtitle=template.theme.subtitle,
                    colors=dict(template.theme.colors),
                )
    if template_id in _BUILTIN_THEMES:
        return _BUILTIN_THEMES[template_id]
    raise ValueError(f"unknown render template: {template_id}")
