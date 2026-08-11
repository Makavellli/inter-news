"""AI 后端工厂: 根据配置选择中文润色 Provider。"""

from __future__ import annotations

from club_news.ai.polish import (
    CodexPolishProvider,
    MockPolishProvider,
    OpenAICompatPolishProvider,
    PolishProvider,
)
from club_news.config.models import AIConfig


def build_polish_provider(config: AIConfig) -> PolishProvider:
    """按 config/ai.yaml 返回对应 Provider, 默认 mock 保证离线可测。"""
    if config.provider == "mock":
        return MockPolishProvider()
    if config.provider == "codex":
        return CodexPolishProvider(config.codex)
    if config.provider == "openai_compat":
        if config.openai_compat is None:
            raise ValueError("provider=openai_compat 需要在 ai.yaml 配置 openai_compat")
        return OpenAICompatPolishProvider(config.openai_compat)
    raise ValueError(f"未知 AI provider: {config.provider}")
