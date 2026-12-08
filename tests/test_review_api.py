"""审稿、重大问题复核及修订共用的结构化调用恢复。"""

from typing import Any
from unittest.mock import MagicMock

import pytest

from club_news.ai.review_api import request_review_json
from club_news.config.models import OpenAICompatAIConfig


@pytest.mark.parametrize("invalid", ["", "不是 JSON", '{"verdicts": ['])
@pytest.mark.parametrize("recovers", [True, False])
def test_review_json_retries_invalid_response_without_changing_material(
    monkeypatch: pytest.MonkeyPatch, invalid: str, recovers: bool
) -> None:
    monkeypatch.setenv("QC_TEST_KEY", "test-only")
    client = MagicMock()
    client.__enter__.return_value = client

    def response(content: str) -> MagicMock:
        result = MagicMock()
        result.choices[0].finish_reason = "stop"
        result.choices[0].message.content = content
        return result

    client.chat.completions.create.side_effect = [
        response(invalid),
        response('{"verdicts": []}' if recovers else invalid),
    ]
    monkeypatch.setattr("club_news.ai.review_api.OpenAI", lambda **_kwargs: client)
    connection = OpenAICompatAIConfig(
        model="test", api_key_env="QC_TEST_KEY", base_url="https://example.com/v1"
    )
    if recovers:
        assert request_review_json(connection, "修订确认", "冻结原文") == {"verdicts": []}
    else:
        with pytest.raises(ValueError, match="自动重试后仍失败"):
            request_review_json(connection, "修订确认", "冻结原文")
    calls: list[Any] = client.chat.completions.create.call_args_list
    assert len(calls) == 2
    assert calls[0].kwargs["messages"][0]["content"] == "修订确认\n输出必须是完整 JSON 对象。"
    assert "上次响应校验失败" in calls[1].kwargs["messages"][0]["content"]
    assert calls[0].kwargs["messages"][1] == calls[1].kwargs["messages"][1]
    assert calls[1].kwargs["temperature"] == 0.0
