"""中文编辑/润色环节测试。"""

from __future__ import annotations

from datetime import UTC, datetime
from pathlib import Path

import pytest
from sqlalchemy import select
from sqlalchemy.orm import Session, sessionmaker

from club_news.ai.polish import MockPolishProvider, PolishResult
from club_news.config.loader import load_config
from club_news.domain.news import NewsItem
from club_news.pipeline.clusterer import cluster_stories
from club_news.pipeline.editor import edit_stories
from club_news.pipeline.scorer import score_stories
from club_news.storage.db import create_engine, create_session_factory
from club_news.storage.migrations import upgrade_to_head
from club_news.storage.models import StoryRecord
from club_news.storage.repository import NewsItemRepository

NOW = datetime.now(UTC)


class FakeChineseProvider:
    """测试用中文 Provider: 返回确定的中文标题与正文。"""

    def polish_story(self, story, items, facts, *, target_language):  # type: ignore[no-untyped-def]
        return PolishResult(
            title_zh="测试中文标题",
            body_zh="测试中文正文内容。",
            notes=["fake"],
        )


def _item(source_id: str, external_id: str, title: str, content: str) -> NewsItem:
    return NewsItem(
        club_id="inter",
        source_id=source_id,
        source_name=source_id,
        source_type="rss" if source_id != "inter_official_news" else "webpage",
        title=title,
        url=f"https://example.com/{external_id}",
        canonical_url=f"https://example.com/{external_id}",
        external_id=external_id,
        content=content,
        published_at=NOW,
        collected_at=NOW,
    )


def _seed(tmp_db_url: str, items: list[NewsItem]) -> sessionmaker[Session]:
    upgrade_to_head(tmp_db_url)
    session_factory = create_session_factory(create_engine(tmp_db_url))
    with session_factory() as session:
        NewsItemRepository(session).upsert(items)
        session.commit()
    return session_factory


def test_edit_stories_mock_and_translated(tmp_config_dir: Path, tmp_db_url: str) -> None:
    session_factory = _seed(
        tmp_db_url,
        [
            _item(
                "inter_official_news",
                "a",
                "Official Inter signing",
                "Official: Inter completed the signing for Player A.",
            ),
            _item(
                "fcinternews",
                "b",
                "Inter training report",
                "The team trained this morning.",
            ),
        ],
    )
    bundle = load_config(tmp_config_dir)

    with session_factory() as session:
        cluster_stories(session, club_id="inter", rules=bundle.clustering)
        score_stories(session, club_id="inter", rules=bundle.scoring)
        summary = edit_stories(
            session, club_id="inter", provider=MockPolishProvider(), target_language="zh-CN"
        )
        session.commit()
        assert summary.edited == 1  # 仅已选中(main)的 Story 进入编辑
        assert summary.failed == 0

    with session_factory() as session:
        official = session.scalar(select(StoryRecord).where(StoryRecord.title.contains("signing")))
        assert official is not None
        assert official.title_zh == official.title  # mock 不翻译
        assert official.edit_status == "raw"
        assert "completed the signing" in (official.body_zh or "")

    with session_factory() as session:
        summary_zh = edit_stories(
            session, club_id="inter", provider=FakeChineseProvider(), target_language="zh-CN"
        )
        session.commit()
        assert summary_zh.edited == 1
        assert summary_zh.failed == 0

    with session_factory() as session:
        story = session.scalar(select(StoryRecord).where(StoryRecord.title.contains("signing")))
        assert story is not None
        assert story.title_zh == "测试中文标题"
        assert story.edit_status == "translated"


class FlakyChineseProvider:
    """部分 Story 失败的测试 Provider。"""

    def __init__(self, fail_titles: set[str]) -> None:
        self._fail = fail_titles

    def polish_story(self, story, items, facts, *, target_language):  # type: ignore[no-untyped-def]
        if story.title in self._fail:
            raise RuntimeError("模拟 AI 失败")
        return PolishResult(title_zh="测试中文标题", body_zh="测试正文。", notes=[])


class AlwaysFailProvider:
    def polish_story(self, story, items, facts, *, target_language):  # type: ignore[no-untyped-def]
        raise RuntimeError("模拟 AI 全挂")


def _two_official_stories(tmp_db_url: str) -> sessionmaker[Session]:
    return _seed(
        tmp_db_url,
        [
            _item(
                "inter_official_news",
                "a",
                "Official Inter signing",
                "Official: Inter completed the signing for Player A.",
            ),
            _item(
                "inter_official_news",
                "b",
                "Official Inter announcement",
                "Official: Inter announced a new deal.",
            ),
        ],
    )


def test_edit_partial_failure_is_attributed(tmp_config_dir: Path, tmp_db_url: str) -> None:
    """单篇失败不中断整体, 失败 Story 标记 error 并返回归因。"""
    session_factory = _two_official_stories(tmp_db_url)
    bundle = load_config(tmp_config_dir)
    with session_factory() as session:
        cluster_stories(session, club_id="inter", rules=bundle.clustering)
        score_stories(session, club_id="inter", rules=bundle.scoring)
        summary = edit_stories(
            session,
            club_id="inter",
            provider=FlakyChineseProvider({"Official Inter signing"}),
            target_language="zh-CN",
        )
        session.commit()
        assert summary.edited == 1
        assert summary.failed == 1
        assert any("Official Inter signing" in detail for detail in summary.failure_details)

    with session_factory() as session:
        failed = session.scalar(select(StoryRecord).where(StoryRecord.title.contains("signing")))
        assert failed is not None
        assert failed.edit_status == "error"
        ok = session.scalar(select(StoryRecord).where(StoryRecord.title.contains("announcement")))
        assert ok is not None
        assert ok.edit_status == "translated"


def test_edit_all_fail_raises_aggregated(tmp_config_dir: Path, tmp_db_url: str) -> None:
    """全部失败时抛出聚合错误, 便于快速定位。"""
    session_factory = _two_official_stories(tmp_db_url)
    bundle = load_config(tmp_config_dir)
    with session_factory() as session:
        cluster_stories(session, club_id="inter", rules=bundle.clustering)
        score_stories(session, club_id="inter", rules=bundle.scoring)
        with pytest.raises(RuntimeError, match="全部失败"):
            edit_stories(
                session,
                club_id="inter",
                provider=AlwaysFailProvider(),
                target_language="zh-CN",
            )
