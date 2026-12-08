"""选稿语义计划的外部调用; ID、覆盖率与引用由流水线另行校验。"""

import json
import os
import subprocess
import tempfile
from pathlib import Path
from typing import Any

from club_news.ai.polish import _parse_json
from club_news.config.models import AIConfig


def generate_coverage_plan(
    config: AIConfig, system_prompt: str, payload: dict[str, Any]
) -> dict[str, Any]:
    """完整传入候选稿和历史稿, 不静默截断; 失败不降级为重复外发。"""
    text = json.dumps(payload, ensure_ascii=False)
    if len(text) > 180_000:
        raise ValueError(f"事件选稿请求为 {len(text):,} 字符, 超过 180,000 字符上限, 未截断材料")
    if config.provider == "openai_compat":
        from openai import OpenAI

        assert config.openai_compat is not None
        key = os.environ.get(config.openai_compat.api_key_env)
        if not key:
            raise RuntimeError(f"缺少环境变量 {config.openai_compat.api_key_env}")
        with OpenAI(
            api_key=key,
            base_url=config.openai_compat.base_url,
            timeout=config.openai_compat.timeout_seconds,
        ) as client:
            response = client.chat.completions.create(
                model=config.openai_compat.model,
                messages=[
                    {"role": "system", "content": system_prompt},
                    {"role": "user", "content": text},
                ],
                response_format={"type": "json_object"},
                temperature=0,
                max_tokens=config.openai_compat.max_tokens,
            )
        choice = response.choices[0]
        if choice.finish_reason != "stop":
            raise RuntimeError(f"事件选稿未完整返回: {choice.finish_reason}")
        return _parse_json(choice.message.content or "")
    if config.provider == "codex":
        with tempfile.TemporaryDirectory() as folder:
            output = Path(folder) / "plan.json"
            command = [config.codex.command, "exec", "-o", str(output)]
            if config.codex.model:
                command += ["--model", config.codex.model]
            command.append(f"{system_prompt}\n\n{text}")
            result = subprocess.run(command, capture_output=True, text=True, timeout=300)
            if result.returncode:
                raise RuntimeError(f"事件选稿失败: {result.stderr[-500:]}")
            return _parse_json(output.read_text(encoding="utf-8"))
    raise ValueError("事件选稿需要openai_compat或codex后端; mock不提供语义去重")
