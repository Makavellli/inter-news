"""中文润色 Provider 多后端: Mock / Codex CLI / OpenAI 兼容 API。"""

from __future__ import annotations

import json
import os
import re
import subprocess
import tempfile
import time
from dataclasses import dataclass, field
from datetime import UTC, datetime
from pathlib import Path
from typing import Any, Protocol
from zoneinfo import ZoneInfo

from club_news.config.models import CodexAIConfig, OpenAICompatAIConfig, PromptConfig
from club_news.storage.models import FactRecord, NewsItemRecord, StoryRecord

_SYSTEM_PROMPT = (
    "你是国际米兰中文新闻编辑。你只能基于提供的正文与事实进行翻译、润色与压缩, "
    "不得凭空补充任何事实。输出必须是 JSON, 字段: title_zh, body_zh, notes。"
    "规则: 1) 若原文提到比赛/事件时间, 正文同时标注当地时间与北京时间; "
    "2) 球员/教练中文名一律使用中文媒体通行译名(如劳塔罗、巴雷拉、巴斯托尼), 不得自行音译。"
)


def resolve_polish_system_prompt(
    prompts: dict[str, PromptConfig] | None,
    prompt_id: str = "polish.zh.v1",
) -> str:
    """从 Prompt 注册表取中文润色系统 Prompt, 缺失时回退内置默认值。"""
    if prompts:
        prompt = prompts.get(prompt_id)
        if prompt is not None and prompt.system_prompt:
            return prompt.system_prompt
    return _SYSTEM_PROMPT


@dataclass(frozen=True)
class PolishResult:
    title_zh: str
    body_zh: str
    notes: list[str] = field(default_factory=list)


class PolishProvider(Protocol):
    """把 Story 加工为中文标题/正文; 实现者不得凭空补充事实。"""

    def polish_story(
        self,
        story: StoryRecord,
        items: list[NewsItemRecord],
        facts: list[FactRecord],
        *,
        target_language: str,
    ) -> PolishResult: ...


class MockPolishProvider:
    """离线占位 Provider: 不翻译, 仅返回原文并标记待接入真实翻译。"""

    def polish_story(
        self,
        story: StoryRecord,
        items: list[NewsItemRecord],
        facts: list[FactRecord],
        *,
        target_language: str,
    ) -> PolishResult:
        body = _latest_body(items)
        return PolishResult(
            title_zh=story.title,
            body_zh=body or story.title,
            notes=["原始语言未翻译: 请将 config/ai.yaml 的 provider 改为 codex 或 openai_compat"],
        )


class OpenAICompatPolishProvider:
    """OpenAI 兼容 API 后端(DeepSeek/Kimi/OpenAI 等), 密钥从环境变量读取。"""

    def __init__(self, config: OpenAICompatAIConfig, system_prompt: str | None = None) -> None:
        self._config = config
        self._system_prompt = system_prompt or _SYSTEM_PROMPT
        api_key = os.environ.get(config.api_key_env)
        if not api_key:
            raise RuntimeError(f"缺少环境变量 {config.api_key_env}")
        from openai import OpenAI

        self._client = OpenAI(
            base_url=config.base_url,
            api_key=api_key,
            timeout=config.timeout_seconds,
        )

    def polish_story(
        self,
        story: StoryRecord,
        items: list[NewsItemRecord],
        facts: list[FactRecord],
        *,
        target_language: str,
    ) -> PolishResult:
        user_prompt = build_polish_prompt(story, items, facts, target_language)
        last_error = ""
        # 推理型模型(response_format=json_object)可能因推理耗尽返回空/截断 JSON,
        # 依次尝试: 带格式 -> 不带格式 -> 不带格式并降低温度, 每次间隔退避。
        for attempt, use_format in enumerate((True, False, False), start=1):
            try:
                kwargs: dict[str, Any] = {
                    "model": self._config.model,
                    "messages": [
                        {"role": "system", "content": self._system_prompt},
                        {"role": "user", "content": user_prompt},
                    ],
                    "temperature": self._config.temperature if attempt < 3 else 0.0,
                    "max_tokens": self._config.max_tokens,
                }
                if use_format:
                    kwargs["response_format"] = {"type": "json_object"}
                response = self._client.chat.completions.create(**kwargs)
                text = response.choices[0].message.content or ""
                data = _parse_json(text)
                return PolishResult(
                    title_zh=str(data["title_zh"]),
                    body_zh=str(data["body_zh"]),
                    notes=_as_string_list(data.get("notes")),
                )
            except Exception as exc:  # 网络/限流/JSON 解析失败都重试
                last_error = str(exc)
                time.sleep(1.0 * attempt)
        raise RuntimeError(f"AI 润色重试 3 次后仍失败: {last_error}")


class CodexPolishProvider:
    """Codex CLI 后端: 使用 codex exec 非交互执行, 消耗 Codex 配额。"""

    def __init__(self, config: CodexAIConfig, system_prompt: str | None = None) -> None:
        self._config = config
        self._system_prompt = system_prompt or _SYSTEM_PROMPT

    def polish_story(
        self,
        story: StoryRecord,
        items: list[NewsItemRecord],
        facts: list[FactRecord],
        *,
        target_language: str,
    ) -> PolishResult:
        prompt_text = build_polish_prompt(story, items, facts, target_language)
        prompt_text = f"{self._system_prompt}\n\n{prompt_text}"
        schema = {
            "type": "object",
            "properties": {
                "title_zh": {"type": "string"},
                "body_zh": {"type": "string"},
                "notes": {"type": "array", "items": {"type": "string"}},
            },
            "required": ["title_zh", "body_zh"],
        }
        with tempfile.TemporaryDirectory() as tmp:
            schema_path = Path(tmp) / "schema.json"
            out_path = Path(tmp) / "out.json"
            schema_path.write_text(json.dumps(schema), encoding="utf-8")
            cmd = [
                self._config.command,
                "exec",
                "--output-schema",
                str(schema_path),
                "-o",
                str(out_path),
                "--dangerously-bypass-approvals-and-sandbox",
            ]
            if self._config.model:
                cmd += ["--model", self._config.model]
            cmd.append(prompt_text)
            result = subprocess.run(cmd, capture_output=True, text=True, timeout=300)
            if result.returncode != 0:
                raise RuntimeError(f"codex exec 失败: {result.stderr[-500:]}")
            data = json.loads(out_path.read_text(encoding="utf-8"))
        return PolishResult(
            title_zh=str(data["title_zh"]),
            body_zh=str(data["body_zh"]),
            notes=_as_string_list(data.get("notes")),
        )


def build_polish_prompt(
    story: StoryRecord,
    items: list[NewsItemRecord],
    facts: list[FactRecord],
    target_language: str,
) -> str:
    """构造润色提示词: 仅包含正文(截断)与已批准事实, 输出 JSON。"""
    materials: list[str] = []
    ordered = sorted(
        items,
        key=lambda it: (it.published_at is not None, it.published_at or it.collected_at),
        reverse=True,
    )
    for item in ordered:
        body = (item.content or item.summary or "")[:3000]
        header = f"[{item.source_id}{_time_annotation(item.published_at)}] {item.title}"
        materials.append(f"{header}\n{body}")
    joined = "\n\n".join(materials)[:30000]
    fact_lines = [f"- {fact.statement}" for fact in facts]
    return (
        f"目标语言: {target_language}\n\n"
        f"原始材料(只允许从此处取材):\n\n{joined}"
        "\n\n已批准事实(不得超出):\n"
        + ("\n".join(fact_lines) if fact_lines else "(无)")
        + '\n\n请返回 JSON: {"title_zh": 中文标题, "body_zh": 中文正文, "notes": [编辑说明]}'
    )


def _time_annotation(published_at: datetime | None) -> str:
    """把原文发布时间标注为罗马时间与北京时间, 供翻译时换算。"""
    if published_at is None:
        return ""
    if published_at.tzinfo is None:
        published_at = published_at.replace(tzinfo=UTC)
    rome = published_at.astimezone(ZoneInfo("Europe/Rome")).strftime("%Y-%m-%d %H:%M")
    beijing = published_at.astimezone(ZoneInfo("Asia/Shanghai")).strftime("%Y-%m-%d %H:%M")
    return f" · 发布于 罗马时间 {rome} / 北京时间 {beijing}"


def _latest_body(items: list[NewsItemRecord]) -> str | None:
    ordered = sorted(
        items,
        key=lambda item: (item.published_at is not None, item.published_at or item.collected_at),
        reverse=True,
    )
    for item in ordered:
        if item.content:
            return item.content
    for item in ordered:
        if item.summary:
            return item.summary
    return None


def _parse_json(text: str) -> dict[str, object]:
    candidates = [text.strip()]
    # 剥离 markdown 代码围栏
    if text.strip().startswith("```"):
        body = re.sub(r"^```(?:json)?\s*|\s*```$", "", text.strip())
        candidates.insert(0, body.strip())
    for candidate in candidates:
        try:
            value = json.loads(candidate)
            if isinstance(value, dict):
                return value
        except json.JSONDecodeError:
            continue
    start = text.find("{")
    end = text.rfind("}")
    if start >= 0 and end > start:
        try:
            value = json.loads(text[start : end + 1])
            if isinstance(value, dict):
                return value
        except json.JSONDecodeError as exc:
            raise RuntimeError(f"AI JSON 解析失败: {exc}") from exc
    snippet = text.strip()[:200] or "(空响应)"
    raise RuntimeError(f"AI 未返回 JSON: {snippet}")


def _as_string_list(value: object) -> list[str]:
    if not isinstance(value, list):
        return []
    return [str(item) for item in value]
