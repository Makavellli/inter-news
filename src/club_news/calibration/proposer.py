"""LLM 调整提案: 根据校准信号生成可验证的分类/排序调整建议。

设计边界(对应 ADR-0019):
- LLM 只做"提案生成", 输出必须通过确定性校验(已知类别/权重名、0~1 区间、关键词非空);
- 提案**永不自动应用**: 由人 review 后手工改 YAML, 或转成 experiment --override 做 A/B 再裁决写回;
- provider 复用 config/ai.yaml(mock 默认, 离线可测; openai_compat 走真实模型)。
"""

from __future__ import annotations

import json
import os
import time
from typing import Any, Protocol

from club_news.config.models import AIConfig, ConfigBundle, OpenAICompatAIConfig, PromptConfig

CALIBRATION_PROMPT_ID = "calibration.propose.v1"

_DEFAULT_SYSTEM_PROMPT = (
    "你是国际米兰新闻流水线的编辑策略分析师。根据给定的人工纠偏信号与当前分类/排序规则, "
    "输出一份调整提案 JSON。只做增量调整, 不推翻整体; 关键词必须小写; 权重必须 0~1; "
    "每条理由必须引用具体信号。"
)


class CalibrationProposer(Protocol):
    """生成校准提案; 实现者不得修改任何配置/数据。"""

    def propose(
        self,
        signals: dict[str, Any],
        bundle: ConfigBundle,
        system_prompt: str | None = None,
    ) -> dict[str, Any]: ...


class MockCalibrationProposer:
    """离线占位: 返回空提案, 便于无密钥时验证链路。"""

    def propose(
        self,
        signals: dict[str, Any],
        bundle: ConfigBundle,
        system_prompt: str | None = None,
    ) -> dict[str, Any]:
        return {
            "proposal": {
                "classification": {},
                "ranking_weights": {},
                "reasoning": ["mock provider: 未调用真实模型"],
            },
            "warnings": [
                "mock provider: 仅返回空提案; 请将 config/ai.yaml 的 provider 改为 openai_compat"
            ],
            "provider": "mock",
            "applied": False,
        }


class OpenAICompatCalibrationProposer:
    """OpenAI 兼容 API 后端(DeepSeek/Kimi 等), 复用 ai.yaml 的 openai_compat 配置。"""

    def __init__(self, config: OpenAICompatAIConfig, system_prompt: str | None = None) -> None:
        self._config = config
        self._system_prompt = system_prompt or _DEFAULT_SYSTEM_PROMPT
        api_key = os.environ.get(config.api_key_env)
        if not api_key:
            raise RuntimeError(f"缺少环境变量 {config.api_key_env}")
        from openai import OpenAI

        self._client = OpenAI(
            base_url=config.base_url,
            api_key=api_key,
            timeout=config.timeout_seconds,
        )

    def propose(
        self,
        signals: dict[str, Any],
        bundle: ConfigBundle,
        system_prompt: str | None = None,
    ) -> dict[str, Any]:
        user_prompt = build_calibration_prompt(signals, bundle)
        raw = _chat_json(
            self._client,
            self._config,
            system_prompt or self._system_prompt,
            user_prompt,
        )
        clean, warnings = validate_proposal(raw, bundle)
        return {
            "proposal": clean,
            "warnings": warnings,
            "provider": "openai_compat",
            "applied": False,
        }


def resolve_calibration_system_prompt(
    prompts: dict[str, PromptConfig] | None,
    prompt_id: str = CALIBRATION_PROMPT_ID,
) -> str | None:
    """从 Prompt 注册表取校准提案系统 Prompt, 缺失时返回 None(用内置默认)。"""
    if prompts:
        prompt = prompts.get(prompt_id)
        if prompt is not None and prompt.system_prompt:
            return prompt.system_prompt
    return None


def build_calibration_proposer(
    config: AIConfig,
    system_prompt: str | None = None,
) -> CalibrationProposer:
    """按 config/ai.yaml 返回校准提案 Provider(mock 默认, 离线可测)。"""
    if config.provider == "mock":
        return MockCalibrationProposer()
    if config.provider == "openai_compat":
        if config.openai_compat is None:
            raise ValueError("provider=openai_compat 需要在 ai.yaml 配置 openai_compat")
        return OpenAICompatCalibrationProposer(config.openai_compat, system_prompt=system_prompt)
    raise ValueError(
        f"calibrate propose 暂不支持 provider={config.provider} (可选 mock/openai_compat)"
    )


def build_calibration_prompt(signals: dict[str, Any], bundle: ConfigBundle) -> str:
    """构造提案提示词: 只包含信号与当前规则, 不包含未来数据。"""
    category_rules = [
        {
            "id": category.id,
            "keywords": category.keywords,
            "content_keywords": category.content_keywords or category.keywords,
        }
        for category in bundle.classification.categories
    ]
    current = {
        "classification_categories": category_rules,
        "renewal_keywords": list(bundle.classification.renewal_keywords),
        "ranking_weights": dict(bundle.ranking.weights),
    }
    return (
        "以下是近期的校准信号(人工纠偏 + 待观察的名宿/媒体言论)与当前规则.\n\n"
        "== 信号 ==\n"
        + json.dumps(signals, ensure_ascii=False, indent=2)
        + "\n\n== 当前规则 ==\n"
        + json.dumps(current, ensure_ascii=False, indent=2)
        + "\n\n请输出 JSON, 字段: "
        + '{"classification": {category_id: {"add_keywords": [...], "remove_keywords": [...]}}, '
        + '"ranking_weights": {权重名: 新值0~1}, "reasoning": [逐条理由]}'
    )


def validate_proposal(
    proposal: dict[str, Any],
    bundle: ConfigBundle,
) -> tuple[dict[str, Any], list[str]]:
    """确定性校验提案: 只保留已知类别/权重, 约束关键词与区间; 不通过的项目进 warnings。"""
    warnings: list[str] = []
    known_categories = {category.id for category in bundle.classification.categories}
    known_weights = set(bundle.ranking.weights)

    clean_classification: dict[str, Any] = {}
    for category_id, ops in (proposal.get("classification") or {}).items():
        if category_id not in known_categories:
            warnings.append(f"未知分类 {category_id!r}, 已忽略")
            continue
        add = _clean_keywords(ops.get("add_keywords") or [])
        remove = _clean_keywords(ops.get("remove_keywords") or [])
        overlap = set(add) & set(remove)
        if overlap:
            warnings.append(f"分类 {category_id!r}: 同词既加又删 {sorted(overlap)}, 已按删除处理")
            add = [word for word in add if word not in overlap]
        clean_classification[category_id] = {
            "add_keywords": add,
            "remove_keywords": remove,
        }

    clean_weights: dict[str, float] = {}
    for name, value in (proposal.get("ranking_weights") or {}).items():
        if name not in known_weights:
            warnings.append(f"未知排序权重 {name!r}, 已忽略")
            continue
        try:
            number = float(value)
        except (TypeError, ValueError):
            warnings.append(f"排序权重 {name!r} 非数值, 已忽略")
            continue
        if not (0.0 <= number <= 1.0):
            warnings.append(f"排序权重 {name!r}={number} 超出 0~1, 已忽略")
            continue
        clean_weights[name] = round(number, 4)

    reasoning = proposal.get("reasoning") or []
    return (
        {
            "classification": clean_classification,
            "ranking_weights": clean_weights,
            "reasoning": [str(item) for item in reasoning if isinstance(item, str)],
        },
        warnings,
    )


def _clean_keywords(items: list[Any]) -> list[str]:
    cleaned: list[str] = []
    for item in items:
        if isinstance(item, str) and item.strip():
            word = item.strip().lower()
            if word not in cleaned:
                cleaned.append(word)
    return cleaned


def _chat_json(
    client: Any, config: OpenAICompatAIConfig, system_prompt: str, user_prompt: str
) -> dict[str, Any]:
    """带重试的 JSON 聊天调用: 带格式 -> 不带格式 -> 降低温度。"""
    last_error = ""
    for attempt, use_format in enumerate((True, False, False), start=1):
        try:
            kwargs: dict[str, Any] = {
                "model": config.model,
                "messages": [
                    {"role": "system", "content": system_prompt},
                    {"role": "user", "content": user_prompt},
                ],
                "temperature": config.temperature if attempt < 3 else 0.0,
                "max_tokens": config.max_tokens,
            }
            if use_format:
                kwargs["response_format"] = {"type": "json_object"}
            response = client.chat.completions.create(**kwargs)
            text = response.choices[0].message.content or ""
            data = _parse_json(text)
            if isinstance(data, dict):
                return data
        except Exception as exc:  # 网络/限流/JSON 解析失败都重试
            last_error = str(exc)
            time.sleep(1.0 * attempt)
    raise RuntimeError(f"calibrate propose 重试 3 次后仍失败: {last_error}")


def _parse_json(text: str) -> dict[str, Any]:
    import re

    candidates = [text.strip()]
    if text.strip().startswith("```"):
        body = re.sub(r"^```(?:json)?s*|s*```$", "", text.strip())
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
