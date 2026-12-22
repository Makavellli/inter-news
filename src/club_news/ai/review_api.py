"""OpenAI 兼容结构化审稿调用与无文稿的连接测试。"""

from __future__ import annotations

import os
from typing import Any

import httpx
from openai import APIError, OpenAI

from club_news.ai.polish import _parse_json
from club_news.config.models import OpenAICompatAIConfig


def request_review_json(
    connection: OpenAICompatAIConfig, prompt: str, payload: str
) -> dict[str, Any]:
    key = os.environ.get(connection.api_key_env)
    if not key:
        raise ValueError(f"未设置密钥环境变量 {connection.api_key_env}")
    try:
        with OpenAI(
            api_key=key,
            base_url=connection.base_url,
            timeout=connection.timeout_seconds,
            # 由审稿层统一切换连接及重试, 避免单个超时接口占满投递窗口。
            max_retries=0,
            http_client=httpx.Client(follow_redirects=False),
        ) as client:
            feedback = ""
            for attempt in range(2):
                response = client.chat.completions.create(
                    model=connection.model,
                    messages=[
                        {
                            "role": "system",
                            "content": prompt + "\n输出必须是完整 JSON 对象。" + feedback,
                        },
                        {"role": "user", "content": payload},
                    ],
                    response_format={"type": "json_object"},
                    temperature=connection.temperature if not attempt else 0.0,
                    max_tokens=connection.max_tokens,
                )
                error = "模型未完整返回 JSON"
                if response.choices and response.choices[0].finish_reason == "stop":
                    try:
                        return _parse_json(response.choices[0].message.content or "")
                    except RuntimeError:
                        error = "模型没有返回有效的 JSON 对象"
                if attempt:
                    raise ValueError(f"{error} (自动重试后仍失败)")
                feedback = (
                    f"\n上次响应校验失败: {error}。请重新完成原任务, "
                    "仅返回完整有效的 JSON 对象, 不加说明或代码围栏。"
                )
    except APIError as exc:
        status = getattr(exc, "status_code", None)
        detail = f"HTTP {status}" if status else type(exc).__name__
        raise RuntimeError(f"模型 API 调用失败 ({detail})") from None
    raise AssertionError("结构化调用应返回结果或抛出错误")


def test_model_connection(connection: OpenAICompatAIConfig) -> None:
    result = request_review_json(
        connection,
        '仅返回这个 JSON 对象, 不加其他字段: {"connected": true}',
        "连接测试",
    )
    if set(result) != {"connected"} or result["connected"] is not True:
        raise ValueError("模型未按要求返回测试 JSON")
