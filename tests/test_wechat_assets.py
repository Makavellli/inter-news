"""装饰素材的路径隔离、离线预览、上传失败与指纹回归。"""

from __future__ import annotations

import shutil
from pathlib import Path
from typing import cast

import pytest
from sqlalchemy import select
from sqlalchemy.orm import Session

from club_news.config.models import WechatConfig
from club_news.storage.models import EditionModuleRecord
from club_news.wechat.assets import embed_preview_assets, load_template_assets
from club_news.wechat.client import WechatClient
from club_news.wechat.publisher import push_edition_draft
from club_news.wechat.renderer import render_wechat_draft_html
from tests.test_wechat import REPO_ROOT, _FakeClient, _seed_edition, _session_factory

V4 = REPO_ROOT / "wechat/meazza_post_wechat_template_refine_v4.html"


class AssetClient(_FakeClient):
    def __init__(self) -> None:
        super().__init__()
        self.assets: list[str] = []

    def upload_inline_image(
        self, content: bytes, filename: str, content_type: str | None = None
    ) -> str:
        assert content and content_type == "image/png"
        self.assets.append(filename)
        return f"https://mmbiz.example/{filename}"


def test_asset_preview_only_replaces_image_source(tmp_path: Path) -> None:
    (tmp_path / "line.png").write_bytes(b"png")
    text = '<img src="wechat-asset:line.png"><p>wechat-asset:line.png</p>'
    assets = load_template_assets(text, tmp_path / "template.html")
    rendered = embed_preview_assets(text, assets)
    assert 'src="data:image/png;base64,' in rendered
    assert "<p>wechat-asset:line.png</p>" in rendered


@pytest.mark.parametrize("name", ["../outside.png", "nested/../../outside.png", "line.svg"])
def test_asset_path_cannot_escape_template(tmp_path: Path, name: str) -> None:
    with pytest.raises(ValueError, match="路径无效"):
        load_template_assets(f'<img src="wechat-asset:{name}">', tmp_path / "template.html")


def test_v4_preview_is_offline_and_test_prefix_does_not_change_header(
    tmp_db_url: str, tmp_path: Path
) -> None:
    factory = _session_factory(tmp_db_url)
    with factory() as session:
        edition = _seed_edition(session)
        module = session.scalar(select(EditionModuleRecord))
        assert module is not None
        module.priority_tier = "P3"
        session.commit()
        result = push_edition_draft(
            session,
            edition_id=edition.id,
            config=WechatConfig(template_path=str(V4), draft_title_prefix="【请勿发布】"),
            config_root=tmp_path / "config",
            outputs_root=tmp_path,
            preview=True,
        )
    text = Path(result["preview_safe_path"]).read_text(encoding="utf-8")
    assert str(result["title"]).startswith("【请勿发布】")
    assert "【请勿发布】" not in text
    assert "font-size:15.4px;" in text
    assert "data:image/png;base64," in text
    assert "wechat-asset:" not in text
    assert "margin:-" not in text


def _push(
    session: Session,
    edition_id: str,
    tmp_path: Path,
    client: _FakeClient,
    config: WechatConfig | None = None,
) -> dict[str, object]:
    return push_edition_draft(
        session,
        edition_id=edition_id,
        config=config or WechatConfig(template_path=str(V4)),
        config_root=tmp_path / "config",
        outputs_root=tmp_path,
        client=cast(WechatClient, client),
        cover_image_url="https://example.com/cover.jpg",
    )


def test_v4_uploads_each_asset_once_and_reuses_without_upload(
    tmp_db_url: str, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(
        "club_news.wechat.publisher._download_image",
        lambda url: (b"img", "cover.jpg", "image/jpeg"),
    )
    factory = _session_factory(tmp_db_url)
    client = AssetClient()
    with factory() as session:
        edition = _seed_edition(session)
        session.commit()
        first = _push(session, edition.id, tmp_path, client)
        second = _push(session, edition.id, tmp_path, client)
    assert first["draft_media_id"] == second["draft_media_id"]
    assert second["reused"] is True
    # 单条新闻没有条间分隔线, 不上传 news-divider 素材。
    assert len(client.assets) == len(set(client.assets)) == 5
    assert client.cover_uploads == len(client.added) == 1
    assert "wechat-asset:" not in client.added[0]["content"]
    assert "data:image" not in client.added[0]["content"]


def test_decoration_upload_failure_stops_before_add(
    tmp_db_url: str, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(
        "club_news.wechat.publisher._download_image",
        lambda url: (b"img", "cover.jpg", "image/jpeg"),
    )

    class FailingClient(AssetClient):
        def upload_inline_image(
            self, content: bytes, filename: str, content_type: str | None = None
        ) -> str:
            raise RuntimeError("upload failed")

    factory = _session_factory(tmp_db_url)
    client = FailingClient()
    with factory() as session:
        edition = _seed_edition(session)
        session.commit()
        with pytest.raises(RuntimeError, match="upload failed"):
            _push(session, edition.id, tmp_path, client)
    assert client.added == []


def test_asset_content_change_blocks_existing_draft(
    tmp_db_url: str, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(
        "club_news.wechat.publisher._download_image",
        lambda url: (b"img", "cover.jpg", "image/jpeg"),
    )
    template = tmp_path / V4.name
    shutil.copyfile(V4, template)
    shutil.copytree(V4.parent / "assets", tmp_path / "assets")
    config = WechatConfig(template_path=str(template))
    factory = _session_factory(tmp_db_url)
    client = AssetClient()
    with factory() as session:
        edition = _seed_edition(session)
        session.commit()
        _push(session, edition.id, tmp_path, client, config)
        (tmp_path / "assets/mail-divider.png").write_bytes(b"changed decoration")
        with pytest.raises(RuntimeError, match="拒绝重复创建"):
            _push(session, edition.id, tmp_path, client, config)
    assert len(client.added) == client.cover_uploads == 1
    assert len(client.assets) == 5


@pytest.mark.parametrize("count", [0, 1, 2, 4])
def test_article_divider_only_between_news(count: int) -> None:
    articles = [
        {"index": str(index), "title": f"title-{index}", "body_html": f"<p>body-{index}</p>"}
        for index in range(count)
    ]
    rendered = render_wechat_draft_html(
        V4.read_text(encoding="utf-8"),
        issue_title="brand",
        issue_date="2026.10.03",
        issue_no="001",
        issue_intro="summary",
        issue_points=[],
        articles=articles,
    )
    assert rendered.count("wechat-asset:assets/news-divider.png") == max(0, count - 1)
    for index in range(count):
        assert rendered.count(f">title-{index}</h2>") == 1
        assert rendered.count(f"<p>body-{index}</p>") == 1


def test_unclosed_article_divider_is_rejected() -> None:
    template = V4.read_text(encoding="utf-8").replace("<!-- end article divider -->", "")
    with pytest.raises(ValueError, match="article divider"):
        render_wechat_draft_html(
            template,
            issue_title="brand",
            issue_date="2026.10.03",
            issue_no="001",
            issue_intro="summary",
            issue_points=[],
            articles=[{"title": "title"}],
        )


def test_asset_style_url_replacement_preserves_plain_body(tmp_path: Path) -> None:
    (tmp_path / "line.png").write_bytes(b"png")
    reference = "wechat-asset:line.png"
    body = f"<p>url({reference})</p>"
    text = f'<section style="background-image:url({reference});">x</section>{body}'
    assets = load_template_assets(text, tmp_path / "template.html")
    assert len(assets) == 1
    rendered = embed_preview_assets(text, assets)
    assert "background-image:url(data:image/png;base64," in rendered
    assert body in rendered


@pytest.mark.parametrize("name", ["../outside.png", "nested/../../outside.png", "line.svg"])
def test_background_asset_path_cannot_escape_template(tmp_path: Path, name: str) -> None:
    with pytest.raises(ValueError, match="路径无效"):
        load_template_assets(
            f'<section style="background-image:url(wechat-asset:{name});"></section>',
            tmp_path / "template.html",
        )
