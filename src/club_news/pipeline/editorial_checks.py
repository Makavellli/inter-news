"""整期去重。只处理编辑副本, 保留原始证据。"""

import re
from typing import Any
from urllib.parse import urlsplit


def photo_key(url: str) -> str:
    """同一 Bynder 素材可以有多个缩略图地址。其他站点保留查询参数。"""
    parts = urlsplit(url)
    match = re.match(r"/asset/([\da-fA-F-]{36})/", parts.path)
    if match and (parts.hostname or "").endswith(".bynder.com"):
        return f"{parts.hostname}/{match[1].lower()}"
    return url.partition("#")[0]


def assign_photos(items: list[dict[str, Any]]) -> list[dict[str, str]]:
    """按实际入选范围分配图片, 锚定正文的照片优先, 其次专访、独立稿、综述。"""
    actions: list[dict[str, str]] = []
    owners: dict[str, tuple[int, int, str, int]] = {}
    for item in items:
        body = item.get("body_zh") or ""
        kind = item.get("coverage_kind", "")
        priority = {"interview": 2, "summary": 0}.get(kind, 1)
        for index, image in enumerate(item.get("body_media", [])):
            key = photo_key(image["url"])
            anchor = image.get("anchor_text")
            anchored = bool(image.get("anchor_date") or (anchor and body.count(anchor) == 1))
            candidate = (int(anchored), priority, item["story_id"], index)
            if key not in owners or candidate[:2] > owners[key][:2]:
                owners[key] = candidate
    for item in items:
        retained = []
        for index, image in enumerate(item.get("body_media", [])):
            _, _, story, position = owners[photo_key(image["url"])]
            if (story, position) == (item["story_id"], index):
                retained.append(image)
            else:
                actions.append(
                    dict(
                        rule="duplicate_photo",
                        story_id=item["story_id"],
                        kept_by=story,
                        url=image["url"],
                        source_url=image.get("source_url", ""),
                    )
                )
        item["body_media"] = retained
    return actions


def remove_duplicate_paragraphs(items: list[dict[str, Any]]) -> list[dict[str, str]]:
    actions: list[dict[str, str]] = []
    paragraphs: dict[str, str] = {}
    # 专访优先保留原话, 综述最后处理, 不改变刊物顺序。
    for item in sorted(items, key=lambda entry: entry["coverage_kind"] == "summary"):
        story = item["story_id"]
        body = item.get("body_zh") or ""
        lines = body.splitlines(keepends=True)
        kept = []
        removed = []
        for line in lines:
            paragraph = line.strip()
            if (
                len(paragraph) >= 24
                and paragraph in paragraphs
                and (paragraphs[paragraph] == story or item["coverage_kind"] == "summary")
            ):
                removed.append(
                    dict(
                        rule="duplicate_paragraph",
                        story_id=story,
                        kept_by=paragraphs[paragraph],
                        excerpt=paragraph,
                    )
                )
            else:
                kept.append(line)
                paragraphs[paragraph] = story
        revised = "".join(kept).strip()
        if (
            removed
            and revised
            and not any(
                image.get("anchor_date")
                or any(r["excerpt"].startswith(image.get("anchor_text") or "") for r in removed)
                for image in item.get("body_media", [])
            )
        ):
            item["body_zh"] = re.sub(r"\n{3,}", "\n\n", revised)
            actions.extend(removed)
    return actions
