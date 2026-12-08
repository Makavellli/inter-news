"""WeChat 公众号草稿箱接入测试: 客户端、模板渲染与发布编排(离线)。"""

from __future__ import annotations

import logging
from pathlib import Path
from types import SimpleNamespace
from typing import Any, cast

import httpx
import pytest
from sqlalchemy import select
from sqlalchemy.orm import Session, sessionmaker

from club_news.config.models import WechatConfig
from club_news.storage.db import create_engine, create_session_factory
from club_news.storage.migrations import upgrade_to_head
from club_news.storage.models import (
    EditionItemRecord,
    EditionModuleRecord,
    EditionRunRecord,
    NewsItemRecord,
    PublicationRecord,
    StoryMemberRecord,
    StoryRecord,
    utcnow,
)
from club_news.wechat.client import WechatApiError, WechatClient
from club_news.wechat.publisher import (
    _enrich_story,
    delete_edition_draft,
    publish_edition_draft,
    push_edition_draft,
)
from club_news.wechat.renderer import render_body_html, render_wechat_draft_html
from club_news.wechat.sanitize import sanitize_wechat_html

REPO_ROOT = Path(__file__).resolve().parents[1]
TEMPLATE_PATH = REPO_ROOT / "wechat" / "meazza_post_wechat_template_refine_v3.html"


def _base_config(**overrides: Any) -> WechatConfig:
    return WechatConfig(template_path=str(TEMPLATE_PATH), **overrides)


def _session_factory(tmp_db_url: str) -> sessionmaker[Session]:
    upgrade_to_head(tmp_db_url)
    return create_session_factory(create_engine(tmp_db_url))


def _seed_edition(session: Session) -> EditionRunRecord:
    edition = EditionRunRecord(
        club_id="inter",
        business_date="2026-08-22",
        profile_id="daily-default",
        profile_version="1",
        input_snapshot_id="snapshot-1",
        status="draft",
        schema_version="1",
        config_hash="cfg",
    )
    session.add(edition)
    session.flush()
    module = EditionModuleRecord(
        edition_id=edition.id,
        module_id="headline",
        module_type="headline",
        title="头条",
        position=0,
        priority_tier="P0",
    )
    session.add(module)
    session.flush()
    session.add(
        EditionItemRecord(
            edition_module_id=module.id,
            story_id=None,
            position=1,
            title="测试新闻标题",
            body="第一段。\n\n第二段。",
            confidence=0.9,
            content_priority=0.8,
            certainty_label="高可信",
            fact_refs=[],
            source_refs=[{"source_name": "inter_official_news", "url": "https://example.com/a"}],
            content_hash="hash-a",
        )
    )
    session.flush()
    return edition


class _FakeClient:
    def __init__(self) -> None:
        self.configured = True
        self.account_fingerprint = "test-account"
        self.added: list[dict[str, Any]] = []
        self.cover_uploads = 0

    def __enter__(self) -> _FakeClient:
        return self

    def __exit__(self, *_args: object) -> None:
        self.close()

    def upload_thumb_image(
        self, content: bytes, filename: str, content_type: str | None = None
    ) -> SimpleNamespace:
        self.cover_uploads += 1
        return SimpleNamespace(media_id="thumb-media-1", url="")

    def add_draft(self, article: dict[str, Any]) -> str:
        self.added.append(article)
        return "draft-media-1"

    def get_draft(self, media_id: str) -> dict[str, Any]:
        assert media_id == "draft-media-1"
        return {"news_item": [self.added[-1]]}

    def list_drafts(
        self, *, offset: int = 0, count: int = 20, no_content: int = 1
    ) -> dict[str, Any]:
        items = (
            [{"media_id": "draft-media-1", "content": {"news_item": [self.added[-1]]}}]
            if self.added
            else []
        )
        return {"total_count": len(items), "item": items[offset : offset + count]}

    def close(self) -> None:
        pass

    def delete_draft(self, media_id: str) -> dict[str, Any]:
        return {"errcode": 0}


def test_render_body_html_escapes_and_splits_paragraphs() -> None:
    out = render_body_html("第一段 <script>alert(1)</script>\n\n第二段")
    assert "&lt;script&gt;" in out
    assert out.count("<p ") == 2


def test_render_body_html_preserves_single_line_breaks() -> None:
    rendered = render_body_html("赛程\r\n第1场: 国米 < 对手\n\n第2场: 客场\r第三场")
    assert rendered.count("<p ") == 4
    assert "&lt;" in rendered
    assert "\n" not in rendered


def test_render_wechat_draft_html_uses_template_markers() -> None:
    template = TEMPLATE_PATH.read_text(encoding="utf-8")
    articles = [
        {
            "index": "01",
            "category": "头条",
            "title_size": "22",
            "title": "标题一",
            "meta_formatted": "2026.08.22 10:00 · Team",
            "image_url": "",
            "body_html": render_body_html("第一段"),
            "source_url": "https://example.com/a",
            "source_name": "官方来源",
        },
        {
            "index": "02",
            "category": "新闻",
            "title_size": "20",
            "title": "标题二",
            "meta_formatted": "2026.08.22 09:00 · Focus",
            "image_url": "https://img.example.com/b.jpg",
            "body_html": render_body_html("第二段"),
            "source_url": "https://example.com/b",
            "source_name": "媒体来源",
        },
    ]
    out = render_wechat_draft_html(
        template,
        issue_title="梅阿查来信",
        issue_date="2026.08.22",
        issue_no="001",
        issue_intro="国际米兰每日新闻精选",
        issue_points=["头条", "新闻"],
        articles=articles,
    )
    assert "梅阿查来信" in out
    assert "{{" not in out
    assert "标题一" in out
    assert "标题二" in out
    assert out.count('src="https://img.example.com/b.jpg"') == 1
    assert 'src=""' not in out


def test_wechat_client_token_cache_and_add_draft() -> None:
    calls: dict[str, int] = {"token": 0}

    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/cgi-bin/token":
            calls["token"] += 1
            return httpx.Response(200, json={"access_token": "tok", "expires_in": 7200})
        if request.url.path == "/cgi-bin/draft/add":
            return httpx.Response(200, json={"media_id": "m1"})
        return httpx.Response(200, json={})

    client = WechatClient(
        _base_config(),
        app_id="app",
        app_secret="secret",
        transport=httpx.MockTransport(handler),
    )
    with client:
        assert client.access_token() == "tok"
        assert client.access_token() == "tok"
        assert (
            client.add_draft({"title": "t", "content": "<p>x</p>", "thumb_media_id": "th"}) == "m1"
        )
    assert calls["token"] == 1


def test_wechat_client_reports_business_error() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, json={"errcode": 40001, "errmsg": "invalid credential"})

    client = WechatClient(
        _base_config(),
        app_id="app",
        app_secret="secret",
        transport=httpx.MockTransport(handler),
    )
    with client, pytest.raises(WechatApiError) as excinfo:
        client.add_draft({"title": "t", "content": "<p>x</p>", "thumb_media_id": "th"})
    assert excinfo.value.errcode == 40001


def test_wechat_client_configured_false_without_credentials(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.delenv("WECHAT_APP_ID", raising=False)
    monkeypatch.delenv("WECHAT_APP_SECRET", raising=False)
    client = WechatClient(_base_config())
    try:
        assert client.configured is False
    finally:
        client.close()


def test_enrich_story_extracts_image_category_and_meta(tmp_db_url: str) -> None:
    session_factory = _session_factory(tmp_db_url)
    with session_factory() as session:
        session.add(StoryRecord(id="s1", club_id="inter", title="Story"))
        news = NewsItemRecord(
            club_id="inter",
            source_id="inter_official_news",
            source_type="webpage",
            external_id="e1",
            title="t",
            url="https://example.com/e1",
            canonical_url="https://example.com/e1",
            collected_at=utcnow(),
            image_url="https://img.example.com/a.jpg",
            category="Team",
        )
        session.add(news)
        session.flush()
        session.add(
            StoryMemberRecord(story_id="s1", news_item_id=news.id, role="source", added_at=utcnow())
        )
        session.commit()
        enriched = _enrich_story(session, "s1", "新闻")
    assert enriched["image_url"] == "https://img.example.com/a.jpg"
    assert "Team" in enriched["meta_formatted"]


def test_preview_writes_html_without_network(tmp_db_url: str, tmp_path: Path) -> None:
    session_factory = _session_factory(tmp_db_url)
    with session_factory() as session:
        edition = _seed_edition(session)
        session.commit()
        edition_id = edition.id

    with session_factory() as session:
        result = push_edition_draft(
            session,
            edition_id=edition_id,
            config=_base_config(),
            config_root=tmp_path / "config",
            outputs_root=tmp_path / "outputs",
            preview=True,
        )
    assert result["preview"] is True
    assert result["digest"] == result["article"]["digest"]
    assert Path(result["preview_path"]).is_file()
    assert "梅阿查来信" in Path(result["preview_path"]).read_text(encoding="utf-8")


def test_push_draft_records_success_publication(
    tmp_db_url: str,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    session_factory = _session_factory(tmp_db_url)
    with session_factory() as session:
        edition = _seed_edition(session)
        session.commit()
        edition_id = edition.id

    monkeypatch.setattr(
        "club_news.wechat.publisher._download_image",
        lambda url: (b"img", "cover.jpg", "image/jpeg"),
    )
    fake = _FakeClient()
    with session_factory() as session:
        result = push_edition_draft(
            session,
            edition_id=edition_id,
            config=_base_config(),
            config_root=tmp_path / "config",
            outputs_root=tmp_path / "outputs",
            client=cast(WechatClient, fake),
            cover_image_url="https://img.example.com/cover.jpg",
            preview=False,
        )
        session.commit()
        record = session.scalar(
            select(PublicationRecord).where(PublicationRecord.edition_id == edition_id)
        )
    assert result["draft_media_id"] == "draft-media-1"
    assert fake.added[0]["thumb_media_id"] == "thumb-media-1"
    assert "测试新闻标题" in fake.added[0]["title"]
    assert "测试新闻标题" in fake.added[0]["digest"]
    assert "gradient(" not in fake.added[0]["content"]
    assert "box-shadow" not in fake.added[0]["content"]
    safe_preview = Path(result["preview_path"]).with_suffix(".wechat-safe.html")
    assert fake.added[0]["content"] == safe_preview.read_text(encoding="utf-8")
    assert record is not None
    assert record.status == "pushed"
    assert record.external_id == "draft-media-1"
    assert record.attempt_count == 1
    assert record.payload["digest"] == fake.added[0]["digest"]


def test_push_draft_is_idempotent_per_edition_and_channel(
    tmp_db_url: str,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    session_factory = _session_factory(tmp_db_url)
    with session_factory() as session:
        edition = _seed_edition(session)
        session.commit()
        edition_id = edition.id

    monkeypatch.setattr(
        "club_news.wechat.publisher._download_image",
        lambda url: (b"img", "cover.jpg", "image/jpeg"),
    )
    fake = _FakeClient()
    with session_factory() as session:
        push_edition_draft(
            session,
            edition_id=edition_id,
            config=_base_config(),
            config_root=tmp_path / "config",
            outputs_root=tmp_path / "outputs",
            client=cast(WechatClient, fake),
            cover_image_url="https://img.example.com/cover.jpg",
            preview=False,
        )
        session.commit()
        result = push_edition_draft(
            session,
            edition_id=edition_id,
            config=_base_config(),
            config_root=tmp_path / "config",
            outputs_root=tmp_path / "outputs",
            client=cast(WechatClient, fake),
            cover_image_url="https://img.example.com/cover.jpg",
            preview=False,
        )
        session.commit()
        records = list(
            session.scalars(
                select(PublicationRecord).where(PublicationRecord.edition_id == edition_id)
            )
        )
    assert len(records) == 1
    assert records[0].attempt_count == 1
    assert len(fake.added) == 1
    assert fake.cover_uploads == 1
    assert result["reused"] is True


def test_push_draft_records_failure_when_cover_missing(tmp_db_url: str, tmp_path: Path) -> None:
    session_factory = _session_factory(tmp_db_url)
    with session_factory() as session:
        edition = _seed_edition(session)
        session.commit()
        edition_id = edition.id

    with session_factory() as session:
        with pytest.raises(RuntimeError, match="没有可用的封面图片"):
            push_edition_draft(
                session,
                edition_id=edition_id,
                config=_base_config(),
                config_root=tmp_path / "config",
                outputs_root=tmp_path / "outputs",
                client=cast(WechatClient, _FakeClient()),
                preview=False,
            )
        session.commit()
        record = session.scalar(
            select(PublicationRecord).where(PublicationRecord.edition_id == edition_id)
        )
    assert record is not None
    assert record.status == "failed"
    assert record.external_id is None
    assert record.attempt_count == 1


@pytest.mark.parametrize("errcode", [40164, 40001, 48001])
def test_cover_upload_preserves_wechat_error_and_failure_audit(
    tmp_db_url: str, tmp_path: Path, monkeypatch: pytest.MonkeyPatch, errcode: int
) -> None:
    factory = _session_factory(tmp_db_url)
    with factory() as session:
        edition = _seed_edition(session)
        session.commit()
        edition_id = edition.id

    class RejectedClient(_FakeClient):
        def upload_thumb_image(
            self, content: bytes, filename: str, content_type: str | None = None
        ) -> SimpleNamespace:
            self.cover_uploads += 1
            raise WechatApiError(f"微信公众号接口拒绝 errcode={errcode}", errcode=errcode)

    client = RejectedClient()
    monkeypatch.setattr(
        "club_news.wechat.publisher._download_image", lambda url: (b"img", "a.jpg", "image/jpeg")
    )
    with factory() as session:
        with pytest.raises(WechatApiError) as error:
            push_edition_draft(
                session,
                edition_id=edition_id,
                config=_base_config(),
                config_root=tmp_path / "config",
                outputs_root=tmp_path / "outputs",
                cover_image_url="https://img.example.com/a.jpg",
                client=cast(WechatClient, client),
            )
        assert error.value.errcode == errcode
        session.commit()
        record = session.scalar(
            select(PublicationRecord).where(PublicationRecord.edition_id == edition_id)
        )
        assert record is not None and record.status == "failed"
        assert record.last_error and f"errcode={errcode}" in record.last_error
        assert record.external_id is None
    assert client.cover_uploads == 1 and not client.added


@pytest.mark.parametrize("change", ["account", "author", "issue_no"])
def test_push_rejects_changed_draft_without_overwriting_audit(
    tmp_db_url: str, tmp_path: Path, monkeypatch: pytest.MonkeyPatch, change: str
) -> None:
    factory = _session_factory(tmp_db_url)
    with factory() as session:
        edition_id = _seed_edition(session).id
        session.commit()
    monkeypatch.setattr(
        "club_news.wechat.publisher._download_image", lambda url: (b"img", "c.jpg", "image/jpeg")
    )
    fake = _FakeClient()
    config = _base_config(cover_image_url="https://example.com/c.jpg")
    with factory() as session:
        push_edition_draft(
            session,
            edition_id=edition_id,
            config=config,
            config_root=tmp_path,
            outputs_root=tmp_path,
            client=cast(WechatClient, fake),
        )
    if change == "account":
        fake.account_fingerprint = "another-account"
    elif change == "author":
        config.defaults.author = "changed"
    else:
        config.issue_no = "002"
    with factory() as session:
        with pytest.raises(RuntimeError, match="拒绝重复创建"):
            push_edition_draft(
                session,
                edition_id=edition_id,
                config=config,
                config_root=tmp_path,
                outputs_root=tmp_path,
                client=cast(WechatClient, fake),
            )
        session.commit()
        record = session.scalar(select(PublicationRecord))
        assert record is not None and record.status == "pushed"
        assert record.external_id == "draft-media-1" and record.attempt_count == 1
    assert len(fake.added) == 1 and fake.cover_uploads == 1


def test_push_unknown_result_reconciles_without_duplicate_creation(
    tmp_db_url: str, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    factory = _session_factory(tmp_db_url)
    with factory() as session:
        edition_id = _seed_edition(session).id
        session.commit()
    monkeypatch.setattr(
        "club_news.wechat.publisher._download_image", lambda url: (b"img", "c.jpg", "image/jpeg")
    )

    class LostResponse(_FakeClient):
        def add_draft(self, article: dict[str, Any]) -> str:
            self.added.append(article)
            raise TimeoutError("response lost after remote creation")

    fake = LostResponse()
    config = _base_config(cover_image_url="https://example.com/c.jpg")
    with factory() as session, pytest.raises(TimeoutError):
        push_edition_draft(
            session,
            edition_id=edition_id,
            config=config,
            config_root=tmp_path,
            outputs_root=tmp_path,
            client=cast(WechatClient, fake),
        )
    with factory() as session:
        record = session.scalar(select(PublicationRecord))
        assert record is not None and record.status == "push_uncertain"
        result = push_edition_draft(
            session,
            edition_id=edition_id,
            config=config,
            config_root=tmp_path,
            outputs_root=tmp_path,
            client=cast(WechatClient, fake),
        )
        assert result["reused"] and record.status == "pushed"
    assert len(fake.added) == 1


def test_delete_updates_publication_and_allows_new_push(
    tmp_db_url: str, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    factory = _session_factory(tmp_db_url)
    with factory() as session:
        edition_id = _seed_edition(session).id
        session.commit()
    monkeypatch.setattr(
        "club_news.wechat.publisher._download_image", lambda url: (b"img", "c.jpg", "image/jpeg")
    )
    fake = _FakeClient()
    config = _base_config(cover_image_url="https://example.com/c.jpg")
    with factory() as session:
        push_edition_draft(
            session,
            edition_id=edition_id,
            config=config,
            config_root=tmp_path,
            outputs_root=tmp_path,
            client=cast(WechatClient, fake),
        )
        delete_edition_draft(
            session, media_id="draft-media-1", config=config, client=cast(WechatClient, fake)
        )
        record = session.scalar(select(PublicationRecord))
        assert record is not None and record.status == "deleted" and record.external_id is None
        push_edition_draft(
            session,
            edition_id=edition_id,
            config=config,
            config_root=tmp_path,
            outputs_root=tmp_path,
            client=cast(WechatClient, fake),
        )
    assert len(fake.added) == 2


def test_remote_draft_success_local_commit_failure_reconciles_receipt(
    tmp_db_url: str, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    factory = _session_factory(tmp_db_url)
    with factory() as session:
        edition_id = _seed_edition(session).id
        session.commit()
    monkeypatch.setattr(
        "club_news.wechat.publisher._download_image", lambda url: (b"img", "c.jpg", "image/jpeg")
    )
    fake = _FakeClient()
    config = _base_config(cover_image_url="https://example.com/c.jpg")
    with factory() as session:
        original_commit = session.commit
        failed = False

        def fail_result_commit() -> None:
            nonlocal failed
            record = session.scalar(select(PublicationRecord))
            if not failed and record is not None and record.external_id:
                failed = True
                raise RuntimeError("local commit failed")
            original_commit()

        monkeypatch.setattr(session, "commit", fail_result_commit)
        with pytest.raises(RuntimeError, match="local commit failed"):
            push_edition_draft(
                session,
                edition_id=edition_id,
                config=config,
                config_root=tmp_path,
                outputs_root=tmp_path,
                client=cast(WechatClient, fake),
            )
    with factory() as session:
        record = session.scalar(select(PublicationRecord))
        assert record is not None and record.status == "push_uncertain"
        result = push_edition_draft(
            session,
            edition_id=edition_id,
            config=config,
            config_root=tmp_path,
            outputs_root=tmp_path,
            client=cast(WechatClient, fake),
        )
        assert result["reused"] and record.status == "pushed"
    assert len(fake.added) == 1


class _FakePublishClient:
    """freepublish 假客户端: submit 返回固定 publish_id, get 按脚本回放状态。"""

    def __init__(self, statuses: list[int]) -> None:
        self.configured = True
        self.account_fingerprint = "test-account"
        self.statuses = list(statuses)
        self.submitted: list[str] = []

    def submit_freepublish(self, media_id: str) -> str:
        self.submitted.append(media_id)
        return "publish-1"

    def get_freepublish(self, publish_id: str) -> dict[str, Any]:
        # 脚本耗尽后无限返回 99(仍在发布中), 供轮询超时用例使用
        status = self.statuses.pop(0) if self.statuses else 99
        detail: dict[str, Any] = {"publish_id": publish_id, "publish_status": status}
        if status == 0:
            detail["article_detail"] = {"item": [{"article_url": "https://mp.example.com/a"}]}
        return detail

    def close(self) -> None:
        pass


def test_wechat_client_freepublish_submit_and_get() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/cgi-bin/token":
            return httpx.Response(200, json={"access_token": "tok", "expires_in": 7200})
        if request.url.path == "/cgi-bin/freepublish/submit":
            return httpx.Response(200, json={"publish_id": "pub-1"})
        if request.url.path == "/cgi-bin/freepublish/get":
            return httpx.Response(200, json={"publish_id": "pub-1", "publish_status": 0})
        return httpx.Response(200, json={})

    client = WechatClient(
        _base_config(),
        app_id="app",
        app_secret="secret",
        transport=httpx.MockTransport(handler),
    )
    with client:
        assert client.submit_freepublish("m1") == "pub-1"
        assert client.get_freepublish("pub-1")["publish_status"] == 0


def _seed_pushed_publication(session_factory: sessionmaker[Session]) -> str:
    with session_factory() as session:
        edition = _seed_edition(session)
        session.flush()
        session.add(
            PublicationRecord(
                club_id="inter",
                business_date="2026-08-22",
                edition_id=edition.id,
                channel_id="wechat",
                status="pushed",
                external_id="draft-media-1",
                payload={"title": "测试"},
                attempt_count=1,
            )
        )
        session.commit()
        return edition.id


def test_publish_rejects_draft_mode(tmp_db_url: str) -> None:
    session_factory = _session_factory(tmp_db_url)
    edition_id = _seed_pushed_publication(session_factory)
    with session_factory() as session, pytest.raises(RuntimeError, match="publish_mode"):
        publish_edition_draft(
            session,
            edition_id=edition_id,
            config=_base_config(),
            client=cast(WechatClient, _FakePublishClient([0])),
        )


def test_publish_requires_existing_draft(tmp_db_url: str) -> None:
    session_factory = _session_factory(tmp_db_url)
    with session_factory() as session:
        edition = _seed_edition(session)
        session.commit()
        edition_id = edition.id
    with session_factory() as session, pytest.raises(RuntimeError, match="尚未推送草稿"):
        publish_edition_draft(
            session,
            edition_id=edition_id,
            config=_base_config(publish_mode="manual"),
            client=cast(WechatClient, _FakePublishClient([0])),
        )


def test_publish_records_published_with_article_url(
    tmp_db_url: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    session_factory = _session_factory(tmp_db_url)
    edition_id = _seed_pushed_publication(session_factory)
    fake = _FakePublishClient([1, 0])
    monkeypatch.setattr("club_news.wechat.publisher.time.sleep", lambda seconds: None)
    with session_factory() as session:
        result = publish_edition_draft(
            session,
            edition_id=edition_id,
            config=_base_config(publish_mode="manual", publish_poll_interval_seconds=1.0),
            client=cast(WechatClient, fake),
        )
        session.commit()
        record = session.scalar(
            select(PublicationRecord).where(PublicationRecord.edition_id == edition_id)
        )
    assert result["status"] == "published"
    assert result["article_url"] == "https://mp.example.com/a"
    assert fake.submitted == ["draft-media-1"]
    assert record is not None
    assert record.status == "published"
    assert record.external_id == "draft-media-1"
    assert record.external_url == "https://mp.example.com/a"
    assert record.payload["publish_id"] == "publish-1"
    # 已发布的 Edition 不允许重复发布
    with session_factory() as session, pytest.raises(RuntimeError, match="已发布"):
        publish_edition_draft(
            session,
            edition_id=edition_id,
            config=_base_config(publish_mode="manual"),
            client=cast(WechatClient, _FakePublishClient([0])),
        )


@pytest.mark.parametrize("status", [2, 3, 4, 5, 6])
def test_publish_records_failure_on_terminal_status(tmp_db_url: str, status: int) -> None:
    session_factory = _session_factory(tmp_db_url)
    edition_id = _seed_pushed_publication(session_factory)
    with session_factory() as session:
        with pytest.raises(RuntimeError, match="正式发布失败"):
            publish_edition_draft(
                session,
                edition_id=edition_id,
                config=_base_config(publish_mode="manual", publish_poll_interval_seconds=1.0),
                client=cast(WechatClient, _FakePublishClient([status])),
            )
        session.commit()
        record = session.scalar(
            select(PublicationRecord).where(PublicationRecord.edition_id == edition_id)
        )
    assert record is not None
    assert record.status == "publish_failed"
    assert record.last_error is not None


def test_publish_returns_publishing_on_poll_timeout(
    tmp_db_url: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    session_factory = _session_factory(tmp_db_url)
    edition_id = _seed_pushed_publication(session_factory)
    monkeypatch.setattr("club_news.wechat.publisher.time.sleep", lambda seconds: None)
    ticks = iter([0.0, 11.0])
    monkeypatch.setattr("club_news.wechat.publisher.time.monotonic", lambda: next(ticks))
    with session_factory() as session:
        result = publish_edition_draft(
            session,
            edition_id=edition_id,
            config=_base_config(
                publish_mode="manual",
                publish_poll_interval_seconds=1.0,
                publish_poll_timeout_seconds=10.0,
            ),
            client=cast(WechatClient, _FakePublishClient([99] * 50)),
        )
        session.commit()
    assert result["status"] == "publishing"
    assert result["article_url"] is None


def test_publish_recovers_after_poll_error_without_resubmitting(tmp_db_url: str) -> None:
    factory = _session_factory(tmp_db_url)
    edition_id = _seed_pushed_publication(factory)

    class PollError(_FakePublishClient):
        def get_freepublish(self, publish_id: str) -> dict[str, Any]:
            raise WechatApiError("network failure")

    fake = PollError([])
    config = _base_config(publish_mode="manual")
    with factory() as session, pytest.raises(WechatApiError):
        publish_edition_draft(
            session, edition_id=edition_id, config=config, client=cast(WechatClient, fake)
        )
    recovered = _FakePublishClient([0])
    with factory() as session:
        record = session.scalar(select(PublicationRecord))
        assert record is not None and record.status == "publishing"
        assert record.payload["publish_id"] == "publish-1"
        result = publish_edition_draft(
            session, edition_id=edition_id, config=config, client=cast(WechatClient, recovered)
        )
    assert result["status"] == "published"
    assert fake.submitted == ["draft-media-1"] and recovered.submitted == []


def test_publish_lost_submit_response_blocks_resubmit(tmp_db_url: str) -> None:
    factory = _session_factory(tmp_db_url)
    edition_id = _seed_pushed_publication(factory)

    class LostSubmit(_FakePublishClient):
        def submit_freepublish(self, media_id: str) -> str:
            self.submitted.append(media_id)
            raise WechatApiError("response lost")

    fake = LostSubmit([])
    config = _base_config(publish_mode="manual")
    with factory() as session, pytest.raises(WechatApiError):
        publish_edition_draft(
            session, edition_id=edition_id, config=config, client=cast(WechatClient, fake)
        )
    with factory() as session:
        record = session.scalar(select(PublicationRecord))
        assert record is not None and record.status == "publish_unknown"
        with pytest.raises(RuntimeError, match="不允许提交"):
            publish_edition_draft(
                session, edition_id=edition_id, config=config, client=cast(WechatClient, fake)
            )
    assert fake.submitted == ["draft-media-1"]


@pytest.mark.parametrize("status", ["failed", "deleted", "publish_failed", "publish_unknown"])
def test_publish_rejects_non_pushed_state(tmp_db_url: str, status: str) -> None:
    factory = _session_factory(tmp_db_url)
    edition_id = _seed_pushed_publication(factory)
    fake = _FakePublishClient([0])
    with factory() as session:
        record = session.scalar(select(PublicationRecord))
        assert record is not None
        record.status = status
        session.commit()
        with pytest.raises(RuntimeError, match="不允许提交"):
            publish_edition_draft(
                session,
                edition_id=edition_id,
                config=_base_config(publish_mode="manual"),
                client=cast(WechatClient, fake),
            )
    assert fake.submitted == []


def test_wechat_transport_error_and_http_log_redact_credentials(
    caplog: pytest.LogCaptureFixture,
) -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/cgi-bin/token":
            return httpx.Response(200, json={"access_token": "private-token", "expires_in": 7200})
        raise httpx.ConnectError(str(request.url), request=request)

    caplog.set_level(logging.INFO, logger="httpx")
    with WechatClient(
        _base_config(),
        app_id="private-app",
        app_secret="private-secret",
        transport=httpx.MockTransport(handler),
    ) as client:
        client.access_token()
        with pytest.raises(WechatApiError) as error:
            client.list_drafts()
    for secret in ("private-app", "private-secret", "private-token"):
        assert secret not in caplog.text
        assert secret not in str(error.value)


def test_sanitize_wechat_html_removes_unsupported_styles() -> None:
    """微信安全版: 渐变换纯色, 移除阴影/flex/定位, 保留表格与内联颜色。"""
    html = (
        '<section style="background:repeating-linear-gradient(-45deg, #071D49 0 12px, '
        '#0757B8 12px 24px);box-shadow:0 1px 3px rgba(0,0,0,.2);display:flex;">'
        '<p style="color:#273142;font-size:16px;">hello</p>'
        '<table style="width:100%;border-collapse:collapse;"><tr><td>x</td></tr></table>'
        "</section>"
    )
    safe = sanitize_wechat_html(html)
    assert "linear-gradient" not in safe
    assert "repeating-linear-gradient" not in safe
    assert "box-shadow" not in safe
    assert "display:flex" not in safe
    assert "color:#273142" in safe
    assert "border-collapse:collapse" in safe
    assert "#071D49" in safe


def test_sanitize_nested_rgba_gradients_preserves_text_and_links() -> None:
    html = (
        '<div style="background:linear-gradient(90deg, rgba(7,87,184,0) 0%, '
        'rgba(7,87,184,.22) 100%);color:#071D49;">'
        '<a href="https://example.com/a">来源 gradient(foo) box-shadow: 事实</a></div>'
    )
    safe = sanitize_wechat_html(html)
    assert "background:rgba(7,87,184,.22);color:#071D49;" in safe
    assert "100%" not in safe
    assert 'href="https://example.com/a"' in safe
    assert "来源 gradient(foo) box-shadow: 事实" in safe
