"""Story clustering and lifecycle tests."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from pathlib import Path

from sqlalchemy import func, select
from sqlalchemy.orm import Session, sessionmaker

from club_news.config.loader import load_config
from club_news.domain.news import NewsItem
from club_news.pipeline.clusterer import cluster_stories, update_story_lifecycle
from club_news.storage.db import create_engine, create_session_factory
from club_news.storage.migrations import upgrade_to_head
from club_news.storage.models import StoryMemberRecord, StoryRecord, utcnow
from club_news.storage.repository import NewsItemRepository

BASE = datetime.now(UTC).replace(hour=8, minute=0, second=0, microsecond=0)


def _item(
    source_id: str,
    external_id: str,
    title: str,
    *,
    canonical: str | None = None,
    published_offset_hours: int = 0,
) -> NewsItem:
    url = f"https://example.com/{external_id}"
    return NewsItem(
        club_id="inter",
        source_id=source_id,
        source_name=source_id,
        source_type="rss" if source_id != "inter_official_news" else "webpage",
        title=title,
        url=url,
        canonical_url=canonical or url,
        external_id=external_id,
        content="body " + external_id,
        published_at=BASE + timedelta(hours=published_offset_hours),
        collected_at=BASE + timedelta(hours=published_offset_hours),
    )


def _seed(
    tmp_db_url: str,
    items: list[NewsItem],
) -> sessionmaker[Session]:
    upgrade_to_head(tmp_db_url)
    session_factory = create_session_factory(create_engine(tmp_db_url))
    with session_factory() as session:
        NewsItemRepository(session).upsert(items)
        session.commit()
    return session_factory


def test_cluster_and_lifecycle(tmp_config_dir: Path, tmp_db_url: str) -> None:
    session_factory = _seed(
        tmp_db_url,
        [
            _item(
                "fcinternews",
                "t1",
                "Inter close to signing Player A",
                published_offset_hours=0,
            ),
            _item("fcinternews", "t2", "Player A signing close at Inter", published_offset_hours=1),
            _item(
                "inter_official_news",
                "t3",
                "Inter complete Player A signing",
                published_offset_hours=2,
            ),
            _item(
                "fcinternews",
                "t4",
                "Inter close to signing Player A",
                canonical="https://example.com/t1",
                published_offset_hours=3,
            ),
            _item("fcinternews", "i1", "Player A suffers injury", published_offset_hours=4),
        ],
    )
    bundle = load_config(tmp_config_dir)
    # 此测试显式验证旧的同源合并选项; 生产默认采用保守策略。
    bundle.clustering.allow_same_source_fuzzy_merge = True

    with session_factory() as session:
        created, total = cluster_stories(session, club_id="inter", rules=bundle.clustering)
        assert created == 2
        assert total == 2
        updated = update_story_lifecycle(session, club_id="inter", rules=bundle.clustering)
        assert updated == 2
        session.commit()

    with session_factory() as session:
        stories = list(session.scalars(select(StoryRecord).order_by(StoryRecord.title)))
        assert len(stories) == 2
        transfer = next(story for story in stories if "signing" in story.title)
        injury = next(story for story in stories if "injury" in story.title)
        assert transfer.status == "official"
        assert injury.status == "active"

        members = session.scalar(select(func.count()).select_from(StoryMemberRecord))
        assert members == 5

    with session_factory() as session:
        created_again, _ = cluster_stories(session, club_id="inter", rules=bundle.clustering)
        session.commit()
        assert created_again == 2

    with session_factory() as session:
        members_again = session.scalar(select(func.count()).select_from(StoryMemberRecord))
        assert members_again == 5


def test_stale_lifecycle(tmp_config_dir: Path, tmp_db_url: str) -> None:
    session_factory = _seed(
        tmp_db_url,
        [
            _item("fcinternews", "s1", "Old transfer story", published_offset_hours=-10 * 24),
        ],
    )
    bundle = load_config(tmp_config_dir)

    with session_factory() as session:
        cluster_stories(session, club_id="inter", rules=bundle.clustering)
        session.commit()

    with session_factory() as session:
        story = session.scalar(select(StoryRecord))
        assert story is not None
        story.last_seen_at = utcnow() - timedelta(days=30)
        session.flush()
        update_story_lifecycle(session, club_id="inter", rules=bundle.clustering)
        session.commit()

    with session_factory() as session:
        story = session.scalar(select(StoryRecord))
        assert story is not None
        assert story.status == "stale"
