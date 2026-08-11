"""AI 后端配置、工厂与提示词构建测试。"""

from __future__ import annotations

from pathlib import Path

import pytest

from club_news.ai.factory import build_polish_provider
from club_news.ai.polish import (
    CodexPolishProvider,
    MockPolishProvider,
    OpenAICompatPolishProvider,
    _parse_json,
    build_polish_prompt,
)
from club_news.config.loader import load_config
from club_news.config.models import AIConfig, OpenAICompatAIConfig
from club_news.storage.models import (
    FactRecord,
    NewsItemRecord,
    StoryRecord,
    utcnow,
)


def test_factory_returns_mock_from_config(tmp_config_dir: Path) -> None:
    bundle = load_config(tmp_config_dir)
    assert bundle.ai.provider == "mock"

    provider = build_polish_provider(bundle.ai)
    assert isinstance(provider, MockPolishProvider)


def test_openai_compat_provider_construction(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("DEEPSEEK_API_KEY", "test-key")
    config = OpenAICompatAIConfig(
        base_url="https://api.deepseek.com",
        api_key_env="DEEPSEEK_API_KEY",
        model="deepseek-chat",
    )

    provider = OpenAICompatPolishProvider(config)

    assert "api.deepseek.com" in str(provider._client.base_url)


def test_openai_compat_missing_key_raises(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("DEEPSEEK_API_KEY", raising=False)
    config = OpenAICompatAIConfig(
        base_url="https://api.deepseek.com",
        api_key_env="DEEPSEEK_API_KEY",
        model="deepseek-chat",
    )

    with pytest.raises(RuntimeError, match="DEEPSEEK_API_KEY"):
        OpenAICompatPolishProvider(config)


def test_factory_unknown_provider_raises() -> None:
    config = AIConfig(provider="mock")
    config.provider = "unknown"  # type: ignore[assignment]

    with pytest.raises(ValueError, match="未知 AI provider"):
        build_polish_provider(config)


def test_codex_provider_config() -> None:
    config = AIConfig(provider="codex")
    provider = build_polish_provider(config)

    assert isinstance(provider, CodexPolishProvider)


def test_build_polish_prompt_includes_materials_and_facts() -> None:
    story = StoryRecord(id="s1", club_id="inter", title="Official Inter signing", status="active")
    item = NewsItemRecord(
        id="n1",
        club_id="inter",
        source_id="inter_official_news",
        source_type="webpage",
        external_id="e1",
        title="Official Inter signing",
        url="https://example.com/1",
        canonical_url="https://example.com/1",
        content="Official: Inter completed the signing for Player A.",
        collected_at=utcnow(),
    )
    fact = FactRecord(
        id="f1",
        story_id="s1",
        club_id="inter",
        statement="Official confirmation for Player A",
        category="official",
        status="draft",
        source_type="official",
    )

    prompt = build_polish_prompt(story, [item], [fact], "zh-CN")

    assert "zh-CN" in prompt
    assert "JSON" in prompt
    assert "completed the signing" in prompt
    assert "Official confirmation for Player A" in prompt


def test_parse_json_accepts_code_fence_and_trailing_text() -> None:
    """AI 返回被代码围栏或尾注包裹的 JSON 时仍可解析。"""
    value = _parse_json('```json\n{"title_zh": "标题", "body_zh": "正文", "notes": []}\n```')
    assert value["title_zh"] == "标题"
    value2 = _parse_json('{"title_zh": "标题"} 说明文字')
    assert value2["title_zh"] == "标题"


def test_parse_json_empty_raises_with_snippet() -> None:
    with pytest.raises(RuntimeError, match="空响应"):
        _parse_json("   ")
