"""AI 后端配置、工厂与提示词构建测试。"""

from __future__ import annotations

import json
from pathlib import Path
from types import SimpleNamespace
from typing import Any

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
        author="Example Writer",
        data={
            "publisher_name": "Example Platform",
            "authors": [{"name": "Example Writer", "role": "记者"}],
        },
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
    assert "Example Platform" in prompt
    assert "Example Writer" in prompt
    assert "记者" in prompt


def test_parse_json_accepts_code_fence_and_trailing_text() -> None:
    """AI 返回被代码围栏或尾注包裹的 JSON 时仍可解析。"""
    value = _parse_json('```json\n{"title_zh": "标题", "body_zh": "正文", "notes": []}\n```')
    assert value["title_zh"] == "标题"
    value2 = _parse_json('{"title_zh": "标题"} 说明文字')
    assert value2["title_zh"] == "标题"


def test_parse_json_empty_raises_with_snippet() -> None:
    with pytest.raises(RuntimeError, match="空响应"):
        _parse_json("   ")


def test_polish_material_keeps_tail_and_rejects_oversize_input() -> None:
    story = StoryRecord(id="s1", club_id="inter", title="两人采访", status="active")
    item = NewsItemRecord(
        club_id="inter",
        source_id="official",
        source_type="webpage",
        title="两人采访",
        url="https://example.com/interview",
        canonical_url="https://example.com/interview",
        collected_at=utcnow(),
        content="前半段。" * 800 + "第二位受访者的完整发言。",
    )
    prompt = build_polish_prompt(story, [item], [], "zh-CN")
    assert "第二位受访者的完整发言。" in prompt
    assert item.url in prompt
    item.content = "x" * 30001
    with pytest.raises(RuntimeError, match="不得静默截断"):
        build_polish_prompt(story, [item], [], "zh-CN")


@pytest.mark.parametrize(
    ("finish_reason", "content"),
    [
        ("length", '{"title_zh":"标题","body_zh":"表面合法但截断的稿件"}'),
        ("stop", '{"title_zh":"标题","body_zh":null}'),
        ("stop", '{"title_zh":"标题","body_zh":"   "}'),
    ],
)
def test_openai_rejects_incomplete_or_empty_article(
    monkeypatch: pytest.MonkeyPatch, finish_reason: str, content: str
) -> None:
    monkeypatch.setenv("DEEPSEEK_API_KEY", "test-key")
    provider = OpenAICompatPolishProvider(
        OpenAICompatAIConfig(
            base_url="https://api.deepseek.com",
            api_key_env="DEEPSEEK_API_KEY",
            model="deepseek-chat",
        )
    )
    calls: list[object] = []

    def complete(**kwargs: object) -> SimpleNamespace:
        calls.append(kwargs)
        return SimpleNamespace(
            choices=[
                SimpleNamespace(
                    finish_reason=finish_reason, message=SimpleNamespace(content=content)
                )
            ]
        )

    monkeypatch.setattr(provider._client.chat.completions, "create", complete)
    monkeypatch.setattr("club_news.ai.polish.time.sleep", lambda _: None)
    story = StoryRecord(id="s1", club_id="inter", title="标题", status="active")
    with pytest.raises(RuntimeError, match="重试 3 次"):
        provider.polish_story(story, [], [], target_language="zh-CN")
    assert len(calls) == 3


@pytest.mark.parametrize("valid_retry", [True, False])
def test_polish_retry_corrects_malformed_scope_without_relaxing_validation(
    monkeypatch: pytest.MonkeyPatch, valid_retry: bool
) -> None:
    monkeypatch.setenv("DEEPSEEK_API_KEY", "test-key")
    provider = OpenAICompatPolishProvider(
        OpenAICompatAIConfig(
            base_url="https://example.com", api_key_env="DEEPSEEK_API_KEY", model="test"
        )
    )
    invalid = json.dumps(
        {
            "title_zh": "标题",
            "body_zh": "正文",
            "club_relevance": {"in_scope": True, "relation": "club_news"},
        }
    )
    valid = json.dumps(
        {
            "title_zh": "标题",
            "body_zh": "正文",
            "club_relevance": {
                "in_scope": True,
                "relation": "club",
                "reason": "原文报道本俱乐部",
                "source_indices": [0],
            },
        }
    )
    calls: list[dict[str, Any]] = []

    def complete(**kwargs: Any) -> SimpleNamespace:
        calls.append(kwargs)
        if len(calls) > 1:
            prompt = kwargs["messages"][1]["content"]
            assert "club_news" in prompt and "reason" in prompt
            assert "上次输出未通过校验" in prompt
        return SimpleNamespace(
            choices=[
                SimpleNamespace(
                    finish_reason="stop",
                    message=SimpleNamespace(
                        content=valid if valid_retry and len(calls) > 1 else invalid
                    ),
                )
            ]
        )

    monkeypatch.setattr(provider._client.chat.completions, "create", complete)
    monkeypatch.setattr("club_news.ai.polish.time.sleep", lambda _: None)
    story = StoryRecord(
        id="s",
        club_id="inter",
        title="标题",
        data={"club_scope_policy": {"primary_subject_only": True, "club_id": "inter"}},
    )
    item = NewsItemRecord(
        url="https://example.com/source",
        source_id="official",
        title="原文",
        collected_at=utcnow(),
        data={},
    )
    if valid_retry:
        result = provider.polish_story(story, [item], [], target_language="zh-CN")
        assert result.club_relevance is not None
        assert result.club_relevance.source_urls == [item.url]
        assert len(calls) == 2
    else:
        with pytest.raises(RuntimeError, match="重试 3 次"):
            provider.polish_story(story, [item], [], target_language="zh-CN")
        assert len(calls) == 3
