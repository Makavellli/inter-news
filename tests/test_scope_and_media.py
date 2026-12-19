"""主体范围与原文图文保留回归。"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import httpx
import pytest
from pydantic import ValidationError
from sqlalchemy import select

from club_news.ai.polish import ClubRelevance, PolishResult, validate_club_relevance
from club_news.config.loader import load_config
from club_news.pipeline.classify import classify_stories
from club_news.pipeline.clusterer import cluster_stories
from club_news.pipeline.compose import compose_edition, load_edition_spec
from club_news.pipeline.editor import edit_stories
from club_news.pipeline.rank import rank_stories
from club_news.pipeline.report import build_daily_report
from club_news.pipeline.scorer import score_stories
from club_news.sources.inter_official import extract_article_text, extract_body_media
from club_news.storage.models import (
    EditionModuleRecord,
    NewsItemRecord,
    PublicationRecord,
    StoryRecord,
)
from club_news.wechat.publisher import build_draft_article, push_edition_draft
from club_news.wechat.renderer import render_body_html
from tests.test_editor import _item, _seed
from tests.test_wechat import (
    TEMPLATE_PATH,
    _base_config,
    _FakeClient,
    _seed_edition,
    _session_factory,
)


def _media() -> list[dict[str, str]]:
    return [
        {
            "url": f"https://example.com/photo-{day}.jpg",
            "anchor_text": f"Player | Inter, {day} March 1980",
            "anchor_date": f"1980-03-{day:02d}",
        }
        for day in range(1, 11)
    ]


def test_extracts_only_body_components_in_source_order() -> None:
    components: list[dict[str, Any]] = []
    for image in _media():
        components.extend(
            [
                {
                    "__typename": "TextComponent",
                    "text": {
                        "json": {
                            "content": [
                                {
                                    "nodeType": "paragraph",
                                    "content": [
                                        {"nodeType": "text", "value": image["anchor_text"]}
                                    ],
                                }
                            ]
                        }
                    },
                },
                {"__typename": "SingleImageComponent", "image": [{"src": image["url"]}]},
            ]
        )
    props = {
        "components": components,
        "relatedNews": [{"src": "https://example.com/unrelated.jpg"}],
        "footer": {"src": "https://example.com/advert.jpg"},
    }
    assert extract_body_media(props) == _media()


def test_training_carousel_keeps_photo_captions_out_of_prose() -> None:
    photos = [
        {
            "src": f"https://example.com/{index}.jpg",
            "description": f"COMO: {name} of the club in action during a training session.",
        }
        for index, name in enumerate(["First", "First", "Second", "Third", "Fourth"])
    ]
    prose = "The players returned to training."
    props = {
        "totalText": prose + " " + ",".join(photo["description"] for photo in photos),
        "components": [
            {
                "__typename": "TextComponent",
                "text": {
                    "json": {
                        "content": [
                            {
                                "nodeType": "paragraph",
                                "content": [{"nodeType": "text", "value": prose}],
                            },
                        ]
                    }
                },
            },
            {"__typename": "CarouselComponent", "type": "Images", "images": photos},
        ],
    }
    assert extract_article_text(props, {}) == prose
    media = extract_body_media(props)
    assert [item["url"] for item in media] == [photos[i]["src"] for i in (0, 2, 3)]
    assert [item["source_caption"] for item in media] == [
        photos[i]["description"] for i in (0, 2, 3)
    ]
    rendered = render_body_html(prose, media=media)
    for item in media:
        image = rendered.index(f'src="{item["url"]}"')
        assert image < rendered.index(f">{item['caption']}</p>", image)
    assert "in action during" not in rendered


def test_gallery_renders_all_ten_photos_next_to_matching_sections() -> None:
    body = "引言。\n\n" + "\n\n".join(f"1980年3月{d}日 比赛{d}。" for d in range(1, 11))
    rendered = render_body_html(body, media=_media())
    assert rendered.count("<img ") == 10
    for day, image in enumerate(_media(), 1):
        assert rendered.index(f"比赛{day}。") < rendered.index(image["url"])
        if day < 10:
            assert rendered.index(image["url"]) < rendered.index(f"比赛{day + 1}。")
    _, html = build_draft_article(
        {
            "modules": [
                {
                    "module_id": "headline",
                    "priority_tier": "P0",
                    "items": [
                        {"story_id": "story", "title": "十个瞬间", "body": body, "source_refs": []}
                    ],
                    "render_hints": {"body_media": {"story": _media()}},
                }
            ]
        },
        issue_title="刊物",
        issue_date="2026.10.31",
        issue_no="1",
        issue_intro="导语",
        template_text=TEMPLATE_PATH.read_text(encoding="utf-8"),
        article_images={"story": "https://example.com/cover-only.jpg"},
        article_meta={},
    )
    assert "cover-only.jpg" not in html
    assert all(image["url"] in html for image in _media())


def test_scope_gate_excludes_generic_news_and_keeps_loaned_player(
    tmp_config_dir: Path, tmp_db_url: str, tmp_path: Path
) -> None:
    bundle = load_config(tmp_config_dir)
    bundle.editorial.primary_subject_only = True
    bundle.scoring.confidence.publisher_confidence = {"fcinternews": 0.6}
    examples = [
        ("napoli", "Hojlund: Napoli must win a trophy"),
        ("election", "FIGC election quorum of 11 clubs"),
        ("dinner", "Cardinale hosts Milan dinner before the derby"),
        ("loan", "Topalovic scores on loan from Inter"),
    ]
    factory = _seed(
        tmp_db_url,
        [_item("fcinternews", key, title, "Source report " + key) for key, title in examples],
    )

    class Provider:
        def polish_story(
            self, story: StoryRecord, items: list[NewsItemRecord], facts: object, **kwargs: object
        ) -> PolishResult:
            assert story.data["club_scope_policy"]["club_id"] == "inter"
            keep = items[0].external_id == "loan"
            return PolishResult(
                "中文 " + items[0].external_id,
                "中文正文",
                club_relevance=ClubRelevance(
                    in_scope=keep,
                    relation="loaned_player" if keep else "incidental",
                    reason="报道外租球员表现" if keep else "主体为其他球队或联赛事件",
                    source_urls=[items[0].url],
                ),
            )

    with factory() as session:
        cluster_stories(session, club_id="inter", rules=bundle.clustering)
        score_stories(session, club_id="inter", rules=bundle.scoring)
        edit_stories(
            session,
            club_id="inter",
            provider=Provider(),
            club=bundle.clubs[0],
            primary_subject_only=True,
        )
        classify_stories(session, club_id="inter", rules=bundle.classification)
        rank_stories(
            session,
            club_id="inter",
            business_date="2026-10-31",
            ranking=bundle.ranking,
            editorial=bundle.editorial,
        )
        record, _ = build_daily_report(
            session,
            club_id="inter",
            report_date="2026-10-31",
            outputs_root=tmp_path,
            primary_subject_only=True,
        )
        assert sum(len(section) for section in record.data["sections"].values()) == 1
        edition = compose_edition(
            session,
            club_id="inter",
            business_date="2026-10-31",
            outputs_root=tmp_path,
            editorial=bundle.editorial,
        )
        items = [i for m in load_edition_spec(session, edition.id)["modules"] for i in m["items"]]
        assert len(items) == 1 and items[0]["title"] == "中文 loan"


def test_scope_requires_valid_original_urls_and_consistent_relation() -> None:
    story = StoryRecord(data={"club_scope_policy": {"primary_subject_only": True}})
    with pytest.raises(ValueError):
        validate_club_relevance(PolishResult("标题", "正文"), story, [])
    with pytest.raises(ValidationError):
        ClubRelevance(
            in_scope=True, relation="unrelated", reason="不相关", source_urls=["https://test"]
        )
    result = PolishResult(
        "标题",
        "正文",
        club_relevance=ClubRelevance(
            in_scope=True,
            relation="club",
            reason="主体明确",
            source_urls=["https://invented.example/"],
        ),
    )
    with pytest.raises(ValueError):
        validate_club_relevance(result, story, [])


def test_scope_source_indices_map_to_original_urls_and_reject_invalid_index() -> None:
    story = StoryRecord(data={"club_scope_policy": {"primary_subject_only": True}})
    raw = _item("inter_official_news", "scope", "Inter", "Source")
    item = NewsItemRecord(url=raw.url, published_at=raw.published_at, collected_at=raw.collected_at)
    relevance = ClubRelevance(in_scope=True, relation="club", reason="本俱乐部", source_indices=[0])
    result = validate_club_relevance(
        PolishResult("标题", "正文", club_relevance=relevance), story, [item]
    )
    assert result.club_relevance is not None
    assert result.club_relevance.source_urls == [item.url]
    with pytest.raises(ValueError, match="材料索引"):
        validate_club_relevance(PolishResult("标题", "正文", club_relevance=relevance), story, [])


def test_failed_scope_review_cannot_reuse_an_old_positive_verdict(
    tmp_config_dir: Path,
    tmp_db_url: str,
    tmp_path: Path,
) -> None:
    bundle = load_config(tmp_config_dir)
    factory = _seed(tmp_db_url, [_item("inter_official_news", "review", "Inter", "Source")])

    class IncompleteProvider:
        def polish_story(self, *args: object, **kwargs: object) -> PolishResult:
            return PolishResult("标题", "正文")

    with factory() as session:
        cluster_stories(session, club_id="inter", rules=bundle.clustering)
        score_stories(session, club_id="inter", rules=bundle.scoring)
        story = session.scalar(select(StoryRecord))
        assert story is not None
        story.data = {**story.data, "club_relevance": {"in_scope": True}}
        with pytest.raises(RuntimeError, match="edit 全部失败"):
            edit_stories(
                session,
                club_id="inter",
                club=bundle.clubs[0],
                primary_subject_only=True,
                provider=IncompleteProvider(),
            )
        assert story.edit_status == "error" and "club_relevance" not in story.data
        report, _ = build_daily_report(
            session,
            club_id="inter",
            report_date="2026-10-31",
            outputs_root=tmp_path,
            primary_subject_only=True,
        )
        assert not any(report.data["sections"].values())


def test_body_media_is_frozen_in_edition_without_new_schema(
    tmp_config_dir: Path, tmp_db_url: str, tmp_path: Path
) -> None:
    bundle = load_config(tmp_config_dir)
    news = _item("inter_official_news", "gallery", "Ten derby moments", "Full original report")
    news.data = {"body_media": [*_media(), _media()[0]]}
    factory = _seed(tmp_db_url, [news])
    with factory() as session:
        cluster_stories(session, club_id="inter", rules=bundle.clustering)
        score_stories(session, club_id="inter", rules=bundle.scoring)
        edition = compose_edition(
            session, club_id="inter", business_date="2026-10-31", outputs_root=tmp_path
        )
        frozen = load_edition_spec(session, edition.id)
        assert len(next(iter(frozen["modules"][0]["render_hints"]["body_media"].values()))) == 10
        selection = next(tmp_path.rglob("selection.json"))
        actions = json.loads(selection.read_text(encoding="utf-8"))["editorial_actions"]
        assert len(actions) == 1 and actions[0]["url"] == _media()[0]["url"]
        replay = compose_edition(
            session,
            club_id="inter",
            business_date="2026-10-31",
            outputs_root=tmp_path,
            input_snapshot_id=edition.input_snapshot_id,
        )
        assert replay.id == edition.id
        assert json.loads(selection.read_text(encoding="utf-8"))["editorial_actions"] == actions
        stored = session.scalar(select(NewsItemRecord))
        assert stored is not None
        stored.data = {"body_media": []}
        session.flush()
        assert load_edition_spec(session, edition.id) == frozen


@pytest.mark.parametrize("upload_inline_images", [True, False])
def test_required_gallery_failure_does_not_create_partial_draft(
    tmp_db_url: str,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    upload_inline_images: bool,
) -> None:
    factory = _session_factory(tmp_db_url)
    fake = _FakeClient()
    gallery = "https://example.com/gallery.jpg"

    def download(url: str) -> tuple[bytes, str, str]:
        if url == gallery:
            raise httpx.ConnectError("gallery download failed")
        return b"cover", "cover.jpg", "image/jpeg"

    monkeypatch.setattr("club_news.wechat.publisher._download_image", download)
    with factory() as session:
        edition = _seed_edition(session)
        module = session.scalar(select(EditionModuleRecord))
        assert module is not None
        module.render_hints = {
            "body_media": {"": [{"url": gallery, "anchor_text": "source", "anchor_date": ""}]}
        }
        session.flush()
        with pytest.raises(httpx.ConnectError):
            push_edition_draft(
                session,
                edition_id=edition.id,
                config=_base_config(
                    cover_image_url="https://example.com/cover.jpg",
                    upload_inline_images=upload_inline_images,
                ),
                config_root=tmp_path,
                outputs_root=tmp_path,
                client=fake,  # type: ignore[arg-type]
            )
        assert fake.added == []
        record = session.scalar(select(PublicationRecord))
        assert record is not None
        assert record.status == "failed"
