"""审核将要推送的公众号文稿, 保留可回读的逐条检查结果。"""

from __future__ import annotations

import json
import re
import tempfile
from collections import Counter
from pathlib import Path
from typing import Any, Literal
from uuid import uuid4

from pydantic import BaseModel, ConfigDict, Field, StrictStr, ValidationError
from sqlalchemy import select
from sqlalchemy.orm import Session

from club_news.ai.review_api import request_review_json
from club_news.config.models import AIConfig, OpenAICompatAIConfig, PromptConfig
from club_news.pipeline.snapshot import snapshot_content_hash
from club_news.pipeline.stage_artifact import add_artifact_input, record_artifact
from club_news.storage.models import (
    EditionRunRecord,
    FactRecord,
    InputSnapshotRecord,
    NewsItemRecord,
    StageArtifactRecord,
)
from club_news.wechat.renderer import body_media_layout

PROMPT_ID = "wechat.review.v1"
CONFIRM_PROMPT_ID = "wechat.review.confirm.v1"
COPYEDIT_PROMPT_ID = "wechat.review.copyedit.v1"
ARTIFACT_TYPE = "wechat_review"
CONTRACT_VERSION = "16"
MAX_BATCH_CHARS = 32_000
MAX_BATCH_ITEMS = 5
ReviewStatus = Literal["passed", "warnings", "blocked", "failed"]


class ReviewIssue(BaseModel):
    model_config = ConfigDict(extra="forbid")

    location: Literal["title", "body", "share_title", "digest"]
    category: Literal["fact", "attribution", "certainty", "headline", "style", "duplicate"]
    severity: Literal["block", "warning"]
    excerpt: StrictStr = Field(min_length=1, max_length=300)
    explanation: StrictStr = Field(min_length=1, max_length=700)
    suggestion: StrictStr = Field(min_length=1, max_length=700)
    evidence_ids: list[StrictStr] = Field(max_length=10)
    evidence_quote: StrictStr = Field(default="", max_length=400)
    replacement: StrictStr | None = Field(default=None, max_length=150)


class CheckedItem(BaseModel):
    model_config = ConfigDict(extra="forbid")

    id: StrictStr
    issues: list[ReviewIssue] = Field(max_length=20)


class ModelReview(BaseModel):
    model_config = ConfigDict(extra="forbid")

    checks: list[CheckedItem]


class BlockerVerdict(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)

    id: str
    confirmed: bool
    reason: str = Field(min_length=1, max_length=700)


class BlockerConfirmation(BaseModel):
    model_config = ConfigDict(extra="forbid")

    verdicts: list[BlockerVerdict]


class RepairVerdict(BlockerVerdict):
    replacement: StrictStr | None = Field(default=None, max_length=500)


class RepairConfirmation(BaseModel):
    model_config = ConfigDict(extra="forbid")

    verdicts: list[RepairVerdict]


class DraftReviewBlocked(RuntimeError):
    def __init__(self, report: dict[str, Any]) -> None:
        self.report = report
        detail = (
            f"发现 {report['blocking_count']} 项须修订问题"
            if report["status"] == "blocked"
            else str(report["error"])
        )
        super().__init__(f"公众号审稿暂停推送: {detail}. 请在公众号草稿页查看审核结果")


def _draft_inputs(
    session: Session, spec: dict[str, Any], article: dict[str, Any]
) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    edition = session.get(EditionRunRecord, spec["edition_id"])
    snapshot = session.get(InputSnapshotRecord, edition.input_snapshot_id) if edition else None
    if snapshot is None:
        raise ValueError("Edition 缺少输入快照, 无法核对原文")
    frozen = {item["story_id"]: item for item in snapshot.payload["items"]}
    stories = [(module, item) for module in spec["modules"] for item in module["items"]]
    if not stories:
        raise ValueError("Edition 未包含可审核新闻")
    news_ids = {member for item in frozen.values() for member in item.get("member_ids", [])}
    fact_ids = {ref for _, story in stories for ref in story["fact_refs"]}
    news = {
        item.id: item
        for item in session.scalars(select(NewsItemRecord).where(NewsItemRecord.id.in_(news_ids)))
    }
    facts = {
        fact.id: fact
        for fact in session.scalars(select(FactRecord).where(FactRecord.id.in_(fact_ids)))
    }
    inputs = []
    for index, (module, story) in enumerate(stories, start=1):
        source = frozen.get(story["story_id"], {})
        member_ids = source.get("member_ids", [])
        if not member_ids or any(member_id not in news for member_id in member_ids):
            raise ValueError(f"第 {index} 条缺少冻结原文")
        evidence = {
            f"S{position}": {
                "url": news[member_id].url,
                "title": news[member_id].title,
                "author": news[member_id].author,
                "authors": news[member_id].data.get("authors", []),
                "body": news[member_id].content or news[member_id].summary or "",
                "published_at": (
                    published_at.isoformat()
                    if (published_at := news[member_id].published_at)
                    else None
                ),
            }
            for position, member_id in enumerate(member_ids, start=1)
        }
        media = (module.get("render_hints", {}).get("body_media") or {}).get(story["story_id"], [])
        captions = [image["caption"].strip() for image in media if image.get("caption", "").strip()]
        for position, photo in enumerate(media, start=1):
            if photo.get("source_caption"):
                evidence[f"P{position}"] = {
                    "url": photo.get("source_url") or photo["url"],
                    "title": "官网照片原始图注",
                    "body": photo["source_caption"],
                    "published_at": None,
                }
        inputs.append(
            {
                "id": str(index),
                "title": story["title"],
                "body": "\n\n".join([story["body"] or "", *captions]).strip(),
                "certainty_label": story.get("certainty_label"),
                "evidence": evidence,
                "facts": [
                    {"statement": facts[ref].statement, "status": facts[ref].status}
                    for ref in story["fact_refs"]
                    if ref in facts
                ],
            }
        )
    # 卡片由已选标题派生。整期检查以逐篇已核对的标题及导语作对照。
    card = {
        "id": "card",
        "share_title": article["title"],
        "digest": article["digest"],
        "evidence": {
            item["id"]: {"title": item["title"], "lead": item["body"].split("\n\n", 1)[0][:300]}
            for item in inputs
        },
    }
    return inputs, card


def _batches(items: list[dict[str, Any]], card: dict[str, Any]) -> list[list[dict[str, Any]]]:
    batches: list[list[dict[str, Any]]] = []
    current: list[dict[str, Any]] = []
    length = 0
    for item in items:
        size = len(json.dumps(item, ensure_ascii=False))
        if size > MAX_BATCH_CHARS:
            raise ValueError(f"第 {item['id']} 条审核材料超出预算, 请先拆稿")
        if current and (len(current) == MAX_BATCH_ITEMS or length + size > MAX_BATCH_CHARS):
            batches.append(current)
            current, length = [], 0
        current.append(item)
        length += size
    if current:
        batches.append(current)
    if len(json.dumps(card, ensure_ascii=False)) > MAX_BATCH_CHARS:
        raise ValueError("整期标题及导语超出审核预算")
    return [*batches, [card]]


def _normalize(text: str) -> str:
    return "".join(text.split())


def _validate_checks(response: dict[str, Any], batch: list[dict[str, Any]]) -> list[dict[str, Any]]:
    checks = ModelReview.model_validate(response).checks
    inputs = {item["id"]: item for item in batch}
    if {check.id for check in checks} != set(inputs) or len(checks) != len(inputs):
        raise ValueError(
            "审核结果漏审、重复或引用未知稿件; 本批必须恰好返回这些字符串 id: "
            + json.dumps(list(inputs), ensure_ascii=False)
        )
    results: list[dict[str, Any]] = []
    for check in checks:
        item = inputs[check.id]
        for issue in check.issues:
            if issue.location not in item or not _normalize(issue.excerpt):
                raise ValueError("问题位置无效")
            if _normalize(issue.excerpt) not in _normalize(item[issue.location]):
                raise ValueError("问题片段不在提交审核的文稿中")
            evidence = item["evidence"]
            if any(ref not in evidence for ref in issue.evidence_ids):
                raise ValueError("问题引用了未知依据")
            if issue.category in {"style", "duplicate"} and issue.severity == "block":
                raise ValueError("表达或重复问题只可给出提示")
            if issue.severity == "block" and not issue.evidence_ids:
                raise ValueError("阻断问题缺少依据")
            if issue.severity == "block":
                quote = _normalize(issue.evidence_quote)
                if not quote or not any(
                    quote in _normalize(str(evidence[ref].get(field) or ""))
                    for ref in issue.evidence_ids
                    for field in ("title", "body", "lead")
                ):
                    raise ValueError(
                        f"稿件 {check.id} 的 {issue.location} "
                        "阻断问题必须逐字引用所指材料的标题或正文"
                        f" (依据 {issue.evidence_ids})。请从单一字段复制一段连续原文, "
                        "保留原语言和标点, 不拼接或翻译"
                    )
            results.append(
                {
                    **issue.model_dump(mode="json"),
                    "item_id": check.id,
                    "item_title": item.get("title", "公众号分享卡片"),
                    "evidence": [
                        {
                            "id": ref,
                            "title": evidence[ref]["title"],
                            "url": evidence[ref].get("url"),
                        }
                        for ref in issue.evidence_ids
                    ],
                }
            )
    return results


def _review_batch(
    connection: OpenAICompatAIConfig, prompt: str, batch: list[dict[str, Any]]
) -> list[dict[str, Any]]:
    payload = json.dumps({"items": batch}, ensure_ascii=False)
    feedback = ""
    for attempt in range(2):
        response = request_review_json(connection, prompt + feedback, payload)
        try:
            return _validate_checks(response, batch)
        except ValueError as exc:
            detail = (
                "JSON 审核字段或类型错误: "
                + "; ".join(
                    f"{'.'.join(str(part) for part in error['loc'])}: {error['type']}"
                    for error in exc.errors(include_input=False)[:5]
                )
                if isinstance(exc, ValidationError)
                else str(exc)
            )
            if attempt:
                if len(batch) > 1:
                    middle = len(batch) // 2
                    return _review_batch(connection, prompt, batch[:middle]) + _review_batch(
                        connection, prompt, batch[middle:]
                    )
                raise ValueError(detail) from None
            feedback = f"\n上次校验失败: {detail}。请重新返回整批完整结果。"
    raise AssertionError("审核重试应返回结果或抛出错误")


def _confirm_blockers(
    connection: OpenAICompatAIConfig,
    prompt: PromptConfig | None,
    batch: list[dict[str, Any]],
    issues: list[dict[str, Any]],
) -> list[dict[str, Any]]:
    proposed = {
        str(index): issue for index, issue in enumerate(issues) if issue["severity"] == "block"
    }
    if not proposed:
        return issues
    if prompt is None or not prompt.system_prompt:
        raise ValueError("缺少重大问题复核 Prompt")
    affected = {issue["item_id"] for issue in proposed.values()}
    payload = json.dumps(
        {
            "items": [item for item in batch if item["id"] in affected],
            "proposed_blockers": proposed,
        },
        ensure_ascii=False,
    )
    try:
        result = BlockerConfirmation.model_validate(
            request_review_json(connection, prompt.system_prompt, payload)
        )
    except ValidationError:
        raise ValueError("重大问题复核返回了无效 JSON 字段") from None
    verdicts = {verdict.id: verdict for verdict in result.verdicts}
    if set(verdicts) != set(proposed) or len(verdicts) != len(result.verdicts):
        raise ValueError("重大问题复核漏项、重复或引用未知问题")
    return [
        {**issue, "confirmation": verdicts[str(index)].reason} if str(index) in verdicts else issue
        for index, issue in enumerate(issues)
        if str(index) not in verdicts or verdicts[str(index)].confirmed
    ]


def _read_report(row: StageArtifactRecord | None) -> dict[str, Any] | None:
    if row is None or row.storage_ref is None:
        return None
    try:
        report = json.loads(Path(row.storage_ref).read_text(encoding="utf-8"))
        if (
            isinstance(report, dict)
            and snapshot_content_hash(report) == row.content_hash
            and report.get("review_key") == row.config_hash
        ):
            return {**report, "artifact_id": row.id, "reviewed_at": row.created_at.isoformat()}
    except (OSError, ValueError):
        pass
    return None


_SCORE = re.compile(r"(?<![\d-])(\d{1,2})\s*[-\u2013—比:\uff1a]\s*(\d{1,2})(?![\d-])")


def unsupported_results(items: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """仅检查明确赛果。缺依据时交给原文修订流程, 不能借用另一场的比分。"""
    issues = []
    for item in items:
        sources = {key: value for key, value in item["evidence"].items() if key.startswith("S")}
        evidence = [f"{source['title']} {source['body']}" for source in sources.values()]
        evidence.extend(f["statement"] for f in item["facts"] if f["status"] == "approved")
        scores = {
            tuple(sorted(match.groups())) for text in evidence for match in _SCORE.finditer(text)
        }
        for location in ("title", "body"):
            for sentence in re.findall(r"[^。\uff01\uff1f\n]+", item[location]):
                for match in _SCORE.finditer(sentence):
                    if tuple(sorted(match.groups())) in scores:
                        continue
                    suffix = sentence[match.end() :].lstrip()
                    result_verb = re.match(
                        r"(?:客场|主场)?(?:大胜|击败|战胜|客胜|完胜|不敌|负于|战平|力克|惨败)",
                        suffix,
                    )
                    scoreline = (
                        location == "title"
                        and re.fullmatch(r"\d\s*[-\u2013—比]\s*\d", match[0])
                        and re.match(r"^[\u4e00-\u9fff]{2,12}\s*$", sentence[: match.start()])
                        and re.match(r"^[\u4e00-\u9fff]{2,12}(?:$|[\uff1a:\uff0c,])", suffix)
                    )
                    if not (result_verb or scoreline):
                        continue
                    issues.append(
                        {
                            "item_id": item["id"],
                            "item_title": item["title"],
                            "location": location,
                            "category": "fact",
                            "severity": "block",
                            "excerpt": sentence[max(0, match.end() - 300) :][:300],
                            "explanation": f"冻结原文及批准事实中找不到赛果 {match[0]}",
                            "suggestion": "删除无依据的赛果, 保留有依据的内容, 不得推算比分。",
                            "replacement": None,
                            "evidence_ids": list(sources)[:10],
                            "evidence_quote": "",
                            "evidence": [
                                {"id": key, "url": s["url"], "title": s["title"]}
                                for key, s in sources.items()
                            ],
                        }
                    )
                    break
    return issues


def repeats_context(original: str, before: str, after: str) -> bool:
    """检查整个替换结果, 避免把片段两侧拼成一个不存在的上下文。"""
    left, _, right = original.partition(before)
    revised = left + after + right
    for side in (left, right):
        for phrase in re.split(r"[\uff1b;。\uff01\uff1f!?\n]", side):
            phrase = phrase.strip()
            if len(phrase) >= 8 and revised.count(phrase) > original.count(phrase):
                return True
    # 标点和少量连接词变化时, 仍检查相邻的长分句。
    clauses = r"[\uff0c,\uff1a:\uff1b;。\uff01\uff1f!?\n]"
    old = Counter(re.split(clauses, original))
    new = Counter(re.split(clauses, revised))
    if any(len(part) >= 8 and count > max(1, old[part]) for part, count in new.items()):
        return True
    # 例如“可以把积分榜放在一边”和“可以先把积分榜放在一边”。
    for part in re.split(clauses, after):
        tail = part[-10:]
        if len(tail) == 10 and revised.count(tail) > max(1, original.count(tail)):
            return True
    return False


def _repair_batches(
    items: list[dict[str, Any]], candidates: dict[str, dict[str, Any]]
) -> list[tuple[dict[str, dict[str, Any]], str]]:
    """按实际序列化长度拆分修订, 每批保留对应稿件和完整证据。"""
    batches: list[tuple[dict[str, dict[str, Any]], str]] = []

    def pack(edits: dict[str, dict[str, Any]]) -> None:
        if not edits:
            return
        ids = {edit["item_id"] for edit in edits.values()}
        payload = json.dumps(
            {"items": [item for item in items if item["id"] in ids], "proposed_edits": edits},
            ensure_ascii=False,
            separators=(",", ":"),
        )
        if len(payload) <= MAX_BATCH_CHARS:
            batches.append((edits, payload))
        elif len(edits) == 1:
            # 不截断证据。原问题仍参加阻断判定。
            next(iter(edits.values()))["issue"]["repair_rejected"] = "input_budget"
        else:
            pairs = list(edits.items())
            middle = len(pairs) // 2
            pack(dict(pairs[:middle]))
            pack(dict(pairs[middle:]))

    for group in _batches(items[:-1], items[-1]):
        ids = {item["id"] for item in group}
        pack({key: edit for key, edit in candidates.items() if edit["item_id"] in ids})
    return batches


def _confirm_copyedits(
    connection: OpenAICompatAIConfig,
    prompt: PromptConfig,
    spec: dict[str, Any],
    items: list[dict[str, Any]],
    issues: list[dict[str, Any]],
    article: dict[str, Any],
) -> list[dict[str, Any]]:
    stories = [item for module in spec["modules"] for item in module["items"]]
    inputs = {str(index): story for index, story in enumerate(stories, start=1)}
    body_media = {
        story_id: media
        for module in spec["modules"]
        for story_id, media in (module.get("render_hints", {}).get("body_media") or {}).items()
    }
    candidates: dict[str, dict[str, Any]] = {}
    for index, issue in enumerate(issues):
        item_id, location = issue["item_id"], issue["location"]
        if item_id == "card":
            field = {"share_title": "title", "digest": "digest"}.get(location)
            if field is None:
                continue
            original = str(article[field])
        elif item_id in inputs and location in ("title", "body"):
            original = inputs[item_id][location] or ""
        else:
            continue
        before, after = issue["excerpt"], issue.get("replacement")
        if (
            after
            and issue["category"] == "style"
            and (
                re.findall(r"\d+|[“”「」『』《》]", before)
                != re.findall(r"\d+|[“”「」『』《》]", after)
            )
        ):
            continue
        if (
            original.count(before) != 1
            or re.search(
                r"[\x00-\x09\x0b-\x1f<>&]" if location == "body" else r"[\x00-\x1f<>&]", before
            )
            or (issue["category"] not in ("style", "duplicate") and not issue["evidence_ids"])
        ):
            continue
        candidates[str(index)] = {
            "before": before,
            "after": after,
            "item_id": item_id,
            "location": location,
            "issue": issue,
        }

    approved: list[dict[str, Any]] = []
    used_spans: dict[tuple[str, str], list[tuple[int, int]]] = {}
    for edits, payload in _repair_batches(items, candidates):
        feedback = ""
        for attempt in range(2):
            try:
                response = RepairConfirmation.model_validate(
                    request_review_json(connection, prompt.system_prompt + feedback, payload)
                )
                verdicts = {verdict.id: verdict for verdict in response.verdicts}
                if set(verdicts) != set(edits) or len(verdicts) != len(response.verdicts):
                    raise ValueError("表达修订复核结果与拟修改项不一致")
                repeated: list[str] = []
                for key, edit in edits.items():
                    verdict = verdicts[key]
                    after = (
                        verdict.replacement if verdict.replacement is not None else edit["after"]
                    )
                    if not verdict.confirmed or after is None:
                        continue
                    if edit["item_id"] == "card":
                        field = {"share_title": "title", "digest": "digest"}[edit["location"]]
                        original = article[field]
                    else:
                        original = inputs[edit["item_id"]][edit["location"]] or ""
                    if repeats_context(original, edit["before"], after):
                        repeated.append(key)
                if repeated and not attempt:
                    raise ValueError(
                        f"修订 id {repeated} 重复了未修改的上下文; replacement 只能替换 "
                        "before 片段, 不得重述其前后的内容。无法安全修订时返回 confirmed=false"
                    )
                break
            except ValueError as exc:
                detail = (
                    "自动修订返回了无效 JSON 字段" if isinstance(exc, ValidationError) else str(exc)
                )
                if attempt:
                    raise ValueError(detail) from None
                feedback = f"\n上次修订校验失败: {detail}。请重新返回全部拟修改项的完整确认结果。"
        for key, edit in edits.items():
            if key in repeated:
                # 只拒绝有问题的替换。原问题仍参与整期阻断判定。
                edit["issue"]["repair_rejected"] = "repeated_context"
                continue
            verdict = verdicts[key]
            after = verdict.replacement if verdict.replacement is not None else edit["after"]
            before, item_id, location = edit["before"], edit["item_id"], edit["location"]
            if after is not None and location == "body":
                after = after.replace("\r\n", "\n")
            invalid_characters = (
                r"[\x00-\x09\x0b-\x1f<>&]" if location == "body" else r"[\x00-\x1f<>&]"
            )
            if (
                not verdict.confirmed
                or after is None
                or (
                    not after.strip()
                    and not (after == "" and edit["issue"]["category"] == "duplicate")
                )
                or after == before
                or re.search(invalid_characters, after)
            ):
                continue
            original = (
                article[{"share_title": "title", "digest": "digest"}[location]]
                if item_id == "card"
                else inputs[item_id][location] or ""
            )
            if not original.replace(before, after, 1).strip():
                continue
            start = original.index(before)
            end = start + len(before)
            spans = used_spans.setdefault((item_id, location), [])
            if any(max(start, left) < min(end, right) for left, right in spans):
                continue
            if edit["issue"]["category"] == "style" and (
                re.findall(r"\d+|[“”「」『』《》]", before)
                != re.findall(r"\d+|[“”「」『』《》]", after)
            ):
                continue
            if location == "body":
                story = inputs[item_id]
                body = story["body"] or ""
                revised = body.replace(before, after, 1)
                media = body_media.get(story["story_id"], [])
                if media and body_media_layout(body, media) != body_media_layout(revised, media):
                    continue
            # 同字段中相互重叠或会改变另一定位片段的替换, 留到下一轮处理。
            if any(
                old["item_id"] == item_id
                and old["location"] == location
                and (
                    before in old["before"]
                    or old["before"] in before
                    or before in old["after"]
                    or old["before"] in after
                )
                for old in approved
            ):
                continue
            approved.append(
                {
                    "before": before,
                    "after": after,
                    "item_id": item_id,
                    "location": location,
                    "reason": verdict.reason,
                }
            )
            spans.append((start, end))
    return approved


def latest_draft_review(session: Session, edition_id: str) -> dict[str, Any] | None:
    reviews = list_draft_reviews(session, edition_id, limit=1)
    return reviews[0] if reviews else None


def list_draft_reviews(
    session: Session, edition_id: str, *, limit: int = 10
) -> list[dict[str, Any]]:
    rows = session.scalars(
        select(StageArtifactRecord)
        .where(
            StageArtifactRecord.artifact_type == ARTIFACT_TYPE,
            StageArtifactRecord.scope_key == edition_id,
        )
        .order_by(StageArtifactRecord.created_at.desc(), StageArtifactRecord.id.desc())
        .limit(limit)
    )
    return [report for row in rows if (report := _read_report(row)) is not None]


def review_draft(
    session: Session,
    *,
    spec: dict[str, Any],
    article: dict[str, Any],
    content_hash: str,
    output_dir: Path,
    ai: AIConfig,
    prompt: PromptConfig | None,
    confirm_prompt: PromptConfig | None,
    copyedit_prompt: PromptConfig | None = None,
    force: bool = False,
) -> dict[str, Any]:
    """主模型技术失败后才使用已配置的备用模型, 每次结果独立留档。"""
    arguments: dict[str, Any] = dict(
        spec=spec,
        article=article,
        content_hash=content_hash,
        output_dir=output_dir,
        prompt=prompt,
        confirm_prompt=confirm_prompt,
        copyedit_prompt=copyedit_prompt,
        force=force,
        completed={},
    )
    primary = _review_draft_once(session, ai=ai, **arguments)
    fallback = ai.for_review_fallback()
    if primary["status"] != "failed" or fallback is None:
        return primary
    attempts = [primary["artifact_id"]]
    result = primary
    for name in [ai.review_fallback_connection, *ai.review_additional_fallbacks]:
        fallback_ai = ai.model_copy(
            update={
                "review_connection": None if name == "$default" else name,
                "review_fallback_connection": None,
                "review_additional_fallbacks": [],
            }
        )
        result = _review_draft_once(session, ai=fallback_ai, **arguments)
        attempts.append(result["artifact_id"])
        if result["status"] != "failed":
            break
    role = "fallback"
    if result["status"] == "failed" and primary["retryable"]:
        arguments["force"] = True
        result = _review_draft_once(session, ai=ai, **arguments)
        attempts.append(result["artifact_id"])
        role = "primary"
    report = {
        **{
            key: value
            for key, value in result.items()
            if key not in ("artifact_id", "reviewed_at", "reused")
        },
        "attempt_id": uuid4().hex,
        "model_connection": name if role == "fallback" else ai.review_connection,
        "model_role": role,
        "fallback_from": primary["artifact_id"],
        "model_attempts": attempts,
    }
    saved = _save_report(session, report, output_dir)
    for source_id in report["model_attempts"]:
        add_artifact_input(
            session,
            output_artifact_id=saved["artifact_id"],
            input_artifact_id=source_id,
            role="model_attempt",
        )
    return saved


def _review_draft_once(
    session: Session,
    *,
    spec: dict[str, Any],
    article: dict[str, Any],
    content_hash: str,
    output_dir: Path,
    ai: AIConfig,
    completed: dict[str, tuple[list[dict[str, Any]], int, str]],
    prompt: PromptConfig | None,
    confirm_prompt: PromptConfig | None,
    copyedit_prompt: PromptConfig | None = None,
    force: bool = False,
) -> dict[str, Any]:
    edition_id = str(spec["edition_id"])
    connection = ai.for_wechat_review()
    input_error = None
    items: list[dict[str, Any]] = []
    card: dict[str, Any] = {}
    try:
        items, card = _draft_inputs(session, spec, article)
    except ValueError as exc:
        input_error = str(exc)
    auto_edit = ai.wechat_review == "auto_edit"
    review_key = snapshot_content_hash(
        {
            "content": content_hash,
            "connection": connection.model_dump(mode="json") if connection else None,
            "resumed_batches": completed,
            "prompt": prompt.model_dump(mode="json") if prompt else None,
            "confirm_prompt": confirm_prompt.model_dump(mode="json") if confirm_prompt else None,
            "auto_edit": auto_edit,
            "copyedit_prompt": (
                copyedit_prompt.model_dump(mode="json") if auto_edit and copyedit_prompt else None
            ),
            "contract": CONTRACT_VERSION,
            "evidence": items,
        }
    )
    previous = _read_report(
        session.scalar(
            select(StageArtifactRecord)
            .where(
                StageArtifactRecord.artifact_type == ARTIFACT_TYPE,
                StageArtifactRecord.scope_key == edition_id,
                StageArtifactRecord.config_hash == review_key,
            )
            .order_by(StageArtifactRecord.created_at.desc(), StageArtifactRecord.id.desc())
            .limit(1)
        )
    )
    if (
        not force
        and previous is not None
        and previous["review_key"] == review_key
        and previous["status"] != "failed"
    ):
        return {**previous, "reused": True}
    issues: list[dict[str, Any]] = []
    status: ReviewStatus = "passed"
    checked_count = 0
    error = None
    dismissed_count = 0
    edits: list[dict[str, Any]] = []
    replayed_findings = False
    try:
        if input_error:
            raise ValueError(input_error)
        if connection is None or prompt is None or not prompt.system_prompt:
            raise ValueError("缺少公众号审稿模型或审核 Prompt")
        prompt_text = prompt.system_prompt
        if auto_edit:
            if copyedit_prompt is None or not copyedit_prompt.system_prompt:
                raise ValueError("缺少表达修订复核 Prompt")
            prompt_text += (
                "\n对有原文依据的队名、译名、时间、身份、归属、确定性错误和明显表达问题, "
                "可附加可选 replacement 字段, "
                "填写 excerpt 对应的纯文本替换内容, 不含解释或换行。"
                "excerpt 必须是对应字段中可唯一定位的一段连续文字。"
                "原表达可接受时无须报告。修订须忠于所给原文, 禁止依据模型记忆补造事实。"
            )
        previous_reports = (
            [
                report
                for report in list_draft_reviews(session, edition_id, limit=50)
                if report["content_hash"] == content_hash
                and report["status"] in ("blocked", "warnings", "failed")
            ]
            if auto_edit
            else []
        )
        replayed_findings = not force and any(
            report["checked_count"] == len(items) + 1 and report.get("issues")
            for report in previous_reports
        )
        for batch in _batches(items, card):
            batch_key = snapshot_content_hash({"batch": batch})
            if batch_key in completed:
                carried, dismissed, _ = completed[batch_key]
                issues.extend(dict(issue) for issue in carried)
                dismissed_count += dismissed
                checked_count += len(batch)
                continue
            proposed = [] if replayed_findings else _review_batch(connection, prompt_text, batch)
            if auto_edit:
                # 同一输入中已记录的问题也必须处理, 不能因模型重审漏报而丢失。
                merged = {
                    (
                        issue["item_id"],
                        issue["location"],
                        issue["category"],
                        issue["excerpt"],
                    ): issue
                    for issue in proposed
                }
                for previous_report in previous_reports:
                    for old_issue in previous_report.get("issues", []):
                        item = next((i for i in batch if i["id"] == old_issue["item_id"]), None)
                        if item is None:
                            continue
                        fields = {
                            key: value
                            for key, value in old_issue.items()
                            if key in ReviewIssue.model_fields
                        }
                        try:
                            validated = _validate_checks(
                                {
                                    "checks": [
                                        {
                                            "id": item["id"],
                                            "issues": [fields],
                                        }
                                    ]
                                },
                                [item],
                            )[0]
                        except ValueError:
                            continue
                        key = (
                            validated["item_id"],
                            validated["location"],
                            validated["category"],
                            validated["excerpt"],
                        )
                        if key not in merged or validated["severity"] == "block":
                            merged[key] = validated
                proposed = list(merged.values())
            confirmed = _confirm_blockers(connection, confirm_prompt, batch, proposed)
            completed[batch_key] = (
                [dict(issue) for issue in confirmed],
                len(proposed) - len(confirmed),
                connection.model,
            )
            dismissed_count += len(proposed) - len(confirmed)
            issues.extend(confirmed)
            checked_count += len(batch)
        for finding in unsupported_results(items):
            if not any(
                issue["severity"] == "block"
                and issue["item_id"] == finding["item_id"]
                and issue["location"] == finding["location"]
                and issue["excerpt"] in finding["excerpt"]
                for issue in issues
            ):
                issues.append(finding)
        status = (
            "blocked"
            if any(i["severity"] == "block" for i in issues)
            else ("warnings" if issues else "passed")
        )
        if auto_edit and issues:
            assert copyedit_prompt is not None
            edits = _confirm_copyedits(
                connection, copyedit_prompt, spec, [*items, card], issues, article
            )
            projected = {item["id"]: dict(item) for item in items}
            for edit in edits:
                if edit["item_id"] != "card":
                    target = projected[edit["item_id"]]
                    field = edit["location"]
                    target[field] = target[field].replace(edit["before"], edit["after"], 1)
            if edits and unsupported_results(list(projected.values())):
                status = "blocked"
                error = "修订后仍有缺乏原文依据的赛果"
                edits = []
    except (ValueError, RuntimeError) as exc:
        status = "failed"
        error = str(exc)
    report = {
        "attempt_id": uuid4().hex,
        "edition_id": edition_id,
        "content_hash": content_hash,
        "review_key": review_key,
        "model": connection.model if connection else None,
        "model_connection": ai.review_connection,
        "prompt_id": PROMPT_ID,
        "prompt_version": prompt.version if prompt else None,
        "confirm_prompt_version": confirm_prompt.version if confirm_prompt else None,
        "copyedit_prompt_version": copyedit_prompt.version
        if auto_edit and copyedit_prompt
        else None,
        "status": status,
        "checked_count": checked_count,
        "batch_models": [value[2] for value in completed.values()],
        "blocking_count": sum(issue["severity"] == "block" for issue in issues),
        "dismissed_count": dismissed_count,
        "issues": issues,
        "edits": edits,
        "replayed_findings": replayed_findings,
        "error": error,
        "retryable": bool(
            status == "failed"
            and input_error is None
            and connection is not None
            and error
            and not any(
                marker in error
                for marker in ("缺少", "未设置密钥", "HTTP 400", "HTTP 401", "HTTP 403", "HTTP 404")
            )
        ),
    }
    return _save_report(session, report, output_dir)


def finalize_confirmed_repairs(
    session: Session,
    report: dict[str, Any],
    content_hash: str,
    output_dir: Path,
) -> dict[str, Any]:
    """汇总整期审核与独立模型已确认的精确修订, 不伪造新一轮全文审核。"""
    repairs = {(e["item_id"], e["location"], e["before"]) for e in report["edits"]}
    resolved = [
        i for i in report["issues"] if (i["item_id"], i["location"], i["excerpt"]) in repairs
    ]
    remaining = [i for i in report["issues"] if i not in resolved]
    if any(i["severity"] == "block" for i in remaining):
        raise DraftReviewBlocked(report)
    final = {
        **{
            key: value
            for key, value in report.items()
            if key not in ("artifact_id", "reviewed_at", "reused")
        },
        "attempt_id": uuid4().hex,
        "content_hash": content_hash,
        "review_key": snapshot_content_hash(
            {"parent": report["artifact_id"], "content": content_hash}
        ),
        "status": "warnings" if remaining else "passed",
        "blocking_count": 0,
        "issues": remaining,
        "edits": [],
        "resolved_issues": resolved,
        "confirmed_repairs": report["edits"],
        "verification_method": "whole_review_plus_independently_confirmed_repairs",
        "source_review_artifact_id": report["artifact_id"],
    }
    result = _save_report(session, final, output_dir)
    add_artifact_input(
        session,
        output_artifact_id=result["artifact_id"],
        input_artifact_id=report["artifact_id"],
        role="confirmed_repairs",
    )
    return result


def _save_report(session: Session, report: dict[str, Any], output_dir: Path) -> dict[str, Any]:
    edition_id = report["edition_id"]
    reports = output_dir / "reviews"
    reports.mkdir(parents=True, exist_ok=True)
    path = reports / f"{edition_id}.{report['attempt_id']}.json"
    with tempfile.NamedTemporaryFile(
        mode="w", encoding="utf-8", dir=reports, suffix=".tmp", delete=False
    ) as stream:
        temp_path = Path(stream.name)
        json.dump(report, stream, ensure_ascii=False, indent=2)
    temp_path.replace(path)
    artifact = record_artifact(
        session,
        artifact_type=ARTIFACT_TYPE,
        scope_key=edition_id,
        contract_version=CONTRACT_VERSION,
        content_hash=snapshot_content_hash(report),
        storage_ref=str(path.resolve()),
        config_hash=report["review_key"],
    )
    edition_artifact = session.scalar(
        select(StageArtifactRecord)
        .where(
            StageArtifactRecord.artifact_type == "edition",
            StageArtifactRecord.scope_key.endswith(f":{edition_id}"),
        )
        .limit(1)
    )
    if edition_artifact is not None:
        add_artifact_input(
            session,
            output_artifact_id=artifact.id,
            input_artifact_id=edition_artifact.id,
            role="edition",
        )
    return {
        **report,
        "artifact_id": artifact.id,
        "reviewed_at": artifact.created_at.isoformat(),
        "reused": False,
    }
