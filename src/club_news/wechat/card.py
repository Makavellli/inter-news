"""从 Edition 已选内容生成公众号分享标题和简介。"""

from __future__ import annotations

import re
from typing import Any

from club_news.config.models import WechatCardPolicy


def build_card_metadata(
    spec: dict[str, Any],
    *,
    brand: str,
    issue_date: str,
    fallback: str,
    policy: WechatCardPolicy,
    title_prefix: str = "",
) -> dict[str, str]:
    """遵循 Edition 次序去重; 后台确定性标签不拼入对外标题或简介。"""
    titles: list[str] = []
    seen: set[str] = set()
    for module in spec.get("modules", []):
        for item in module.get("items") or []:
            title = _plain(str(item.get("title") or ""))
            key = str(item.get("story_id") or title)
            if not title or key in seen:
                continue
            seen.add(key)
            titles.append(compact_title(title, policy.item_max_chars))

    heading = _plain(brand)
    if policy.include_date:
        heading += f" · {issue_date}"
    title_budget = policy.title_max_chars - len(title_prefix)
    if len(heading) + 13 > title_budget:
        raise ValueError("品牌/日期/测试前缀过长, 无法在分享标题中容纳新闻内容")
    title_topics = _join_topics(titles, policy.title_max_items, title_budget - len(heading) - 1)
    title = title_prefix + heading + ("｜" + title_topics if title_topics else "")  # noqa: RUF001
    digest = _join_topics(titles, policy.digest_max_items, policy.digest_max_chars)
    return {
        "title": title,
        "digest": digest or compact_title(_plain(fallback), policy.digest_max_chars),
    }


def _plain(text: str) -> str:
    return re.sub(r"\s+", " ", text).strip()


def compact_title(text: str, limit: int) -> str:
    if len(text) <= limit:
        return text
    if text.startswith("【") and "】" in text:
        end = text.index("】") + 1
        if limit - end < 4:
            raise ValueError("分享卡片长度不足, 无法完整保留确定性标签")
        return text[:end] + compact_title(text[end:], limit - end)
    # 优先保留完整首句/首个新闻要点; 冒号保留, 避免删除说话人或报道归属。
    first = re.split(r"[，；。！？]|[,;!?](?:\s|$)", text, maxsplit=1)[0].strip()  # noqa: RUF001
    if first and len(first) <= limit:
        return first
    return text[: max(limit - 1, 0)].rstrip() + "…"


def _join_topics(titles: list[str], count: int, limit: int) -> str:
    parts: list[str] = []
    for title in titles[:count]:
        remaining = limit - sum(len(part) for part in parts) - len(parts)
        if remaining < 12 and parts:
            break
        parts.append(compact_title(title, remaining))
    return "；".join(parts)  # noqa: RUF001
