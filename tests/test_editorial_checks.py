"""2026-12-19 赛后刊物回归: 图集、采访归属、修订拼接与比分。"""

from typing import Any

import pytest

from club_news.config.models import OpenAICompatAIConfig, PromptConfig
from club_news.pipeline.editorial_checks import assign_photos, remove_duplicate_paragraphs
from club_news.wechat.review import _confirm_copyedits, repeats_context, unsupported_results


@pytest.mark.parametrize("severity", ["warning", "block"])
def test_duplicate_replacement_preserves_issue_and_other_edits(
    severity: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    suffix = "恰尔汗奥卢或替补待命"
    article = {"title": "赛前安排: 国米预计双前锋, " + suffix, "digest": "赛前安排摘要"}
    issues = [
        dict(
            item_id="card",
            location=field,
            excerpt=excerpt,
            category="headline",
            severity=severity,
            evidence_ids=["1"],
        )
        for field, excerpt in [
            ("share_title", "赛前安排: 国米预计双前锋"),
            ("digest", "赛前安排摘要"),
        ]
    ]
    prompts: list[str] = []

    def model(connection: Any, prompt: str, payload: str) -> dict[str, Any]:
        prompts.append(prompt)
        return {
            "verdicts": [
                dict(id="0", confirmed=True, reason="前瞻", replacement="前瞻, " + suffix),
                dict(id="1", confirmed=True, reason="精简", replacement="前瞻摘要"),
            ]
        }

    monkeypatch.setattr("club_news.wechat.review.request_review_json", model)
    edits = _confirm_copyedits(
        OpenAICompatAIConfig(model="test", base_url="https://example.com", api_key_env="KEY"),
        PromptConfig(system_prompt="repair"),
        {"modules": []},
        [{"id": "card"}],
        issues,
        article,
    )
    assert len(prompts) == 2 and "['0']" in prompts[1]
    assert [edit["after"] for edit in edits] == ["前瞻摘要"]
    assert issues[0]["repair_rejected"] == "repeated_context"
    assert issues[0]["severity"] == severity


def test_shared_photos_keep_distinct_source_galleries() -> None:
    source = "https://club.bynder.com/asset/12345678-1111-2222-3333-012345678901/"
    common = {"url": source + "thumbnail/a"}
    first = {"url": "https://example.org/goal.jpg", "anchor_text": "首球"}
    second = {"url": "https://example.org/celebration.jpg"}
    portrait = {"url": "https://example.org/player.jpg"}
    alternate = {"url": source + "thumbnail/b"}
    articles: list[dict[str, Any]] = [
        dict(
            story_id="match",
            coverage_kind="summary",
            body_zh="首球回放",
            body_media=[common, first, second, first],
        ),
        dict(story_id="player", coverage_kind="interview", body_media=[alternate, portrait, first]),
    ]
    actions = assign_photos(articles)
    assert articles[0]["body_media"] == [first, second]
    assert articles[1]["body_media"] == [alternate, portrait]
    assert [action["kept_by"] for action in actions] == ["player", "match", "match"]
    assert assign_photos(articles) == []


def test_summary_keeps_unique_details_and_interview_keeps_quote() -> None:
    quote = "他谈到这次一线队首秀时说\uff0c自己每天都在训练中向身边的队友们学习。"
    articles: list[dict[str, Any]] = [
        dict(story_id="match", coverage_kind="summary", body_zh=f"赛况。\n\n{quote}"),
        dict(story_id="player", coverage_kind="interview", body_zh=quote),
    ]
    actions = remove_duplicate_paragraphs(articles)
    assert actions[0]["kept_by"] == "player"
    assert [entry["body_zh"] for entry in articles] == ["赛况。", quote]


def test_copyedit_does_not_echo_untouched_suffix() -> None:
    before = "博维奥完成一线队首秀\uff1b国米小将博维奥完成一线队首秀"
    suffix = "\uff1a梦想成真\uff0c向巴斯托尼学习"
    original = "客场取胜\uff0c" + before + suffix
    assert repeats_context(original, before, "博维奥完成一线队首秀" + suffix)
    assert not repeats_context(original, before, "博维奥完成一线队首秀")
    assert repeats_context(
        "他说\uff0c认为到了单场决胜时\uff0c可以先把联赛积分榜放在一边。",
        "他说",
        "他说\uff0c可以把联赛积分榜放在一边",
    )


def test_unsupported_score_cannot_borrow_another_articles_evidence() -> None:
    item: dict[str, Any] = dict(
        id="1",
        title="判罚回看",
        body="客场4-0击败对手。",
        evidence={"S1": dict(title="判罚", body="VAR确认最后一球。", url="https://example.org")},
        facts=[],
    )
    other = dict(
        item, id="2", evidence={"S1": dict(title="4-0", body="战报", url="https://example.org/b")}
    )
    (finding,) = unsupported_results([item, other])
    assert finding["severity"] == "block" and finding["item_id"] == "1"
    item.update(title="莱切0-4国际米兰", body="判罚回看。")
    assert unsupported_results([item])[0]["location"] == "title"
    item.update(title="北京时间01:30开球")
    item.update(body="客场5比1击败对手。")
    item["evidence"]["S1"]["title"] = "Lecce 1-5 Inter"
    assert not unsupported_results([item])
