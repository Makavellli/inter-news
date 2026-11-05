"""分享卡片内容、确定性限定与长度边界。"""

from __future__ import annotations

from copy import deepcopy
from typing import Any

import pytest

from club_news.config.models import WechatCardPolicy
from club_news.wechat.card import build_card_metadata


def _card(spec: dict[str, Any], **options: Any) -> dict[str, str]:
    return build_card_metadata(
        spec,
        brand="梅阿查来信",
        issue_date="2026.10.04",
        fallback="国际米兰每日新闻精选",
        policy=WechatCardPolicy(**options),
    )


def test_card_uses_news_content_and_changes_with_edition() -> None:
    spec = {
        "modules": [
            {"items": [{"story_id": "a", "title": "国米2-0取胜", "certainty_label": "官方已确认"}]},
            {
                "items": [
                    {"story_id": "b", "title": "队长完成训练", "certainty_label": "官方已确认"}
                ]
            },
            {
                "items": [
                    {"story_id": "c", "title": "青训公布新赛程", "certainty_label": "官方已确认"}
                ]
            },
        ]
    }
    original = deepcopy(spec)
    result = _card(spec)
    assert result["title"].startswith("梅阿查来信")
    assert "国米2-0取胜" in result["title"] and "队长完成训练" in result["title"]
    assert "2026.10.04" not in result["title"]
    assert all(
        title in result["digest"] for title in ("国米2-0取胜", "队长完成训练", "青训公布新赛程")
    )
    assert "蓝黑世界" not in result["digest"]
    assert spec == original
    spec["modules"][0]["items"][0]["title"] = "国米3-1取胜"
    changed = _card(spec)
    assert changed != result and "2-0" not in changed["title"]


def test_card_deduplicates_and_keeps_qualifiers_in_news_not_metadata_labels() -> None:
    spec = {
        "modules": [
            {
                "items": [
                    {"story_id": "a", "title": "球员可能转会", "certainty_label": "据单一来源"}
                ]
            },
            {
                "items": [
                    {"story_id": "a", "title": "球员可能转会", "certainty_label": "据单一来源"}
                ]
            },
            {"items": [{"title": "俱乐部可能报价", "certainty_label": "传闻"}]},
        ]
    }
    original = deepcopy(spec)
    result = _card(spec)
    for text in result.values():
        assert text.count("球员可能转会") == 1
        assert "球员可能转会" in text and "俱乐部可能报价" in text
        assert "【据单一来源】" not in text and "【传闻】" not in text
    assert spec == original


def test_card_date_option_and_prefix_both_obey_title_limit() -> None:
    spec = {"modules": [{"items": [{"title": "球员" * 100, "certainty_label": "据单一来源"}]}]}
    result = build_card_metadata(
        spec,
        brand="梅阿查来信",
        issue_date="2026.10.04",
        fallback="新闻精选",
        policy=WechatCardPolicy(include_date=True),
        title_prefix="【请勿发布】",
    )
    assert result["title"].startswith("【请勿发布】梅阿查来信 · 2026.10.04")
    assert "【据单一来源】" not in result["title"] and "【据单一来源】" not in result["digest"]
    assert len(result["title"]) <= 64 and len(result["digest"]) <= 120


def test_card_shortens_at_clause_without_removing_speaker() -> None:
    title = "教练：球队完成训练，" + "等待赛季开始" * 20  # noqa: RUF001
    spec = {"modules": [{"items": [{"title": title}]}]}
    result = _card(spec)
    assert "教练：球队完成训练" in result["title"]  # noqa: RUF001
    assert "等待赛季开始" not in result["title"]


def test_empty_card_has_explicit_fallback() -> None:
    result = _card({"modules": [{"items": [{"title": " "}]}]})
    assert result == {"title": "梅阿查来信", "digest": "国际米兰每日新闻精选"}


def test_card_rejects_brand_that_crowds_out_news() -> None:
    with pytest.raises(ValueError, match="过长"):
        build_card_metadata(
            {"modules": []},
            brand="品牌" * 30,
            issue_date="2026.10.04",
            fallback="新闻",
            policy=WechatCardPolicy(),
        )
