"""Phase 11: Edition compose/render 与 StageArtifact 测试。"""

from __future__ import annotations

import json
from datetime import UTC, datetime
from pathlib import Path
from typing import cast

from sqlalchemy import func, select
from sqlalchemy.orm import Session, sessionmaker

from club_news.config.loader import load_config
from club_news.domain.news import NewsItem
from club_news.pipeline.clusterer import cluster_stories
from club_news.pipeline.compose import compose_edition, render_edition_artifact
from club_news.pipeline.provenance import analyze_provenance
from club_news.pipeline.scorer import score_stories
from club_news.pipeline.stage_artifact import prune_stage_artifacts
from club_news.storage.db import create_engine, create_session_factory
from club_news.storage.migrations import upgrade_to_head
from club_news.storage.models import (
    EditionItemRecord,
    EditionModuleRecord,
    EditionRunRecord,
    InputSnapshotRecord,
    RenderArtifactRecord,
    StageArtifactInputRecord,
    StageArtifactRecord,
)
from club_news.storage.repository import NewsItemRepository

NOW = datetime.now(UTC)
DATE = "2026-08-11"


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


def test_compose_and_render_phase11(tmp_config_dir: Path, tmp_db_url: str, tmp_path: Path) -> None:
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
                "Romano reports Inter transfer",
                "According to Fabrizio Romano, the transfer fee is agreed.",
            ),
        ],
    )
    bundle = load_config(tmp_config_dir)
    outputs_root = tmp_path / "outputs"

    with session_factory() as session:
        cluster_stories(session, club_id="inter", rules=bundle.clustering)
        analyze_provenance(session, club_id="inter", reporters=bundle.reporters)
        score_stories(session, club_id="inter", rules=bundle.scoring)
        edition = compose_edition(
            session,
            club_id="inter",
            business_date=DATE,
            outputs_root=outputs_root,
            config_hash="cfg-1",
        )
        session.commit()
        edition_id = edition.id

    with session_factory() as session:
        runs = list(session.scalars(select(EditionRunRecord)))
        assert len(runs) == 1
        modules = list(
            session.scalars(
                select(EditionModuleRecord).where(EditionModuleRecord.edition_id == edition_id)
            )
        )
        assert {m.module_type for m in modules} == {"headline", "brief"}
        items = list(
            session.scalars(
                select(EditionItemRecord).where(
                    EditionItemRecord.edition_module_id.in_([m.id for m in modules])
                )
            )
        )
        assert len(items) == 2
        edition_path = (
            outputs_root
            / DATE
            / "inter"
            / "editions"
            / "daily-default"
            / edition_id
            / "edition.json"
        )
        assert edition_path.is_file()
        payload = json.loads(edition_path.read_text(encoding="utf-8"))
        assert payload["schema_version"] == "1"

    # 幂等: 同一身份重新 compose 只保留一份 Edition
    with session_factory() as session:
        compose_edition(
            session,
            club_id="inter",
            business_date=DATE,
            outputs_root=outputs_root,
            config_hash="cfg-1",
        )
        session.commit()

    with session_factory() as session:
        assert session.scalar(select(func.count()).select_from(EditionRunRecord)) == 1
        current_edition_id = session.scalar(select(EditionRunRecord.id))
        assert current_edition_id is not None

    # 确定性渲染
    with session_factory() as session:
        paths = render_edition_artifact(
            session,
            edition_id=current_edition_id,
            outputs_root=outputs_root,
            formats=("markdown", "html"),
        )
        session.commit()
        assert paths["markdown"].is_file()
        assert paths["html"].is_file()
        first_md = paths["markdown"].read_bytes()

    with session_factory() as session:
        assert session.scalar(select(func.count()).select_from(RenderArtifactRecord)) == 2
        types = set(session.scalars(select(StageArtifactRecord.artifact_type)))
        assert {"edition", "render"} <= types

    with session_factory() as session:
        paths2 = render_edition_artifact(
            session,
            edition_id=current_edition_id,
            outputs_root=outputs_root,
            formats=("markdown",),
        )
        session.commit()
        assert paths2["markdown"].read_bytes() == first_md


def _seed_pipeline(
    tmp_config_dir: Path,
    tmp_db_url: str,
    items: list[NewsItem],
) -> sessionmaker[Session]:
    """完整离线跑 cluster/provenance/score 并返回 session 工厂。"""
    session_factory = _seed(tmp_db_url, items)
    bundle = load_config(tmp_config_dir)
    with session_factory() as session:
        cluster_stories(session, club_id="inter", rules=bundle.clustering)
        analyze_provenance(session, club_id="inter", reporters=bundle.reporters)
        score_stories(session, club_id="inter", rules=bundle.scoring)
        session.commit()
    return session_factory


def _edition_payload(outputs_root: Path, edition_id: str) -> dict[str, object]:
    path = (
        outputs_root / DATE / "inter" / "editions" / "daily-default" / edition_id / "edition.json"
    )
    return cast(dict[str, object], json.loads(path.read_text(encoding="utf-8")))


def test_replay_from_fixed_snapshot_not_affected_by_future_story(
    tmp_config_dir: Path, tmp_db_url: str, tmp_path: Path
) -> None:
    """固定快照重放: 之后新增的新闻不会改变历史 Edition 内容 hash。"""
    session_factory = _seed_pipeline(
        tmp_config_dir,
        tmp_db_url,
        [
            _item("inter_official_news", "a", "Official Inter signing", "Official signing done."),
        ],
    )
    outputs_root = tmp_path / "outputs"
    with session_factory() as session:
        edition = compose_edition(
            session,
            club_id="inter",
            business_date=DATE,
            outputs_root=outputs_root,
            config_hash="cfg-1",
        )
        session.commit()
        snapshot_id = edition.input_snapshot_id
        first_edition_id = edition.id
    first_payload = _edition_payload(outputs_root, first_edition_id)

    # 未来新增一条新闻并重新评分, 构成新的数据库状态
    with session_factory() as session:
        NewsItemRepository(session).upsert(
            [_item("fcinternews", "future", "Future transfer news", "Future story content.")]
        )
        session.commit()
    with session_factory() as session:
        bundle = load_config(tmp_config_dir)
        cluster_stories(session, club_id="inter", rules=bundle.clustering)
        analyze_provenance(session, club_id="inter", reporters=bundle.reporters)
        score_stories(session, club_id="inter", rules=bundle.scoring)
        session.commit()

    # 用同一快照重放: 结果与首次完全一致, 且只保留同一身份 Edition
    with session_factory() as session:
        edition2 = compose_edition(
            session,
            club_id="inter",
            business_date=DATE,
            outputs_root=outputs_root,
            config_hash="cfg-1",
            input_snapshot_id=snapshot_id,
        )
        session.commit()
        assert edition2.id == first_edition_id
        count = session.scalar(select(func.count()).select_from(EditionRunRecord))
        assert count == 1

    assert _edition_payload(outputs_root, first_edition_id) == first_payload


def test_compose_as_of_excludes_later_decisions(
    tmp_config_dir: Path, tmp_db_url: str, tmp_path: Path
) -> None:
    """as_of 只允许读取该时点之前的决策, 之后的新 Story 不进入 Edition。"""
    from datetime import timedelta

    session_factory = _seed_pipeline(
        tmp_config_dir,
        tmp_db_url,
        [
            _item("inter_official_news", "a", "Early official news", "Early content."),
        ],
    )
    # 先跑一条, 把它的决策时间放到过去
    with session_factory() as session:
        from club_news.storage.models import StoryDecisionRecord

        early_decision = session.scalar(select(StoryDecisionRecord))
        assert early_decision is not None
        early_decision.decided_at = NOW - timedelta(days=2)
        session.commit()

    with session_factory() as session:
        NewsItemRepository(session).upsert(
            [_item("fcinternews", "b", "Late transfer rumour", "Late content.")]
        )
        session.commit()
    with session_factory() as session:
        bundle = load_config(tmp_config_dir)
        cluster_stories(session, club_id="inter", rules=bundle.clustering)
        analyze_provenance(session, club_id="inter", reporters=bundle.reporters)
        score_stories(session, club_id="inter", rules=bundle.scoring)
        session.commit()
    with session_factory() as session:
        from club_news.storage.models import StoryDecisionRecord, StoryRecord

        # 最终评分会重建所有决策, 这里按标题显式设置各自决策时间
        early_story = session.scalar(
            select(StoryRecord).where(StoryRecord.title == "Early official news")
        )
        late_story = session.scalar(
            select(StoryRecord).where(StoryRecord.title == "Late transfer rumour")
        )
        assert early_story is not None and late_story is not None
        early_decision = session.scalar(
            select(StoryDecisionRecord).where(StoryDecisionRecord.story_id == early_story.id)
        )
        late_decision = session.scalar(
            select(StoryDecisionRecord).where(StoryDecisionRecord.story_id == late_story.id)
        )
        assert early_decision is not None and late_decision is not None
        early_decision.decided_at = NOW - timedelta(days=2)
        late_decision.decided_at = NOW
        session.commit()

    outputs_root = tmp_path / "outputs"
    cutoff = NOW - timedelta(days=1)
    with session_factory() as session:
        edition = compose_edition(
            session,
            club_id="inter",
            business_date=DATE,
            outputs_root=outputs_root,
            config_hash="cfg-1",
            as_of=cutoff,
        )
        session.commit()
        snapshot = session.get(InputSnapshotRecord, edition.input_snapshot_id)
        assert snapshot is not None
        assert len(snapshot.payload["items"]) == 1

    payload = _edition_payload(outputs_root, edition.id)
    modules = cast(list[dict[str, object]], payload["modules"])
    items = [item for module in modules for item in cast(list[dict[str, object]], module["items"])]
    assert len(items) == 1
    assert items[0]["title"] == "Early official news"


def test_two_profiles_coexist_same_date(
    tmp_config_dir: Path, tmp_db_url: str, tmp_path: Path
) -> None:
    """同一日期两个 Profile 的 Edition 互不覆盖。"""
    session_factory = _seed_pipeline(
        tmp_config_dir,
        tmp_db_url,
        [
            _item("inter_official_news", "a", "Official Inter signing", "Official signing done."),
            _item("fcinternews", "b", "Romano reports transfer", "Fee agreed per Romano."),
        ],
    )
    outputs_root = tmp_path / "outputs"
    with session_factory() as session:
        edition_a = compose_edition(
            session,
            club_id="inter",
            business_date=DATE,
            outputs_root=outputs_root,
            profile_id="daily-default",
            config_hash="cfg-1",
        )
        edition_b = compose_edition(
            session,
            club_id="inter",
            business_date=DATE,
            outputs_root=outputs_root,
            profile_id="transfer-radar",
            config_hash="cfg-1",
        )
        session.commit()
        ids = {edition_a.id, edition_b.id}
        assert len(ids) == 2

    with session_factory() as session:
        rows = list(session.scalars(select(EditionRunRecord)))
        assert {row.profile_id for row in rows} == {"daily-default", "transfer-radar"}
        assert len(rows) == 2


def test_artifact_dag_edges_and_prune_policy(
    tmp_config_dir: Path, tmp_db_url: str, tmp_path: Path
) -> None:
    """快照→Edition→Render 有 DAG 边; 孤儿中间 Artifact 可清理, 契约产物受保护。"""
    session_factory = _seed_pipeline(
        tmp_config_dir,
        tmp_db_url,
        [_item("inter_official_news", "a", "Official Inter signing", "Official signing done.")],
    )
    outputs_root = tmp_path / "outputs"
    with session_factory() as session:
        edition = compose_edition(
            session,
            club_id="inter",
            business_date=DATE,
            outputs_root=outputs_root,
            config_hash="cfg-1",
        )
        render_edition_artifact(
            session,
            edition_id=edition.id,
            outputs_root=outputs_root,
            formats=("markdown", "html"),
        )
        session.commit()

    with session_factory() as session:
        edges = list(session.scalars(select(StageArtifactInputRecord)))
        roles = {(edge.output_artifact_id, edge.input_artifact_id, edge.role) for edge in edges}
        snapshot_artifact = session.scalar(
            select(StageArtifactRecord).where(StageArtifactRecord.artifact_type == "input_snapshot")
        )
        edition_artifact = session.scalar(
            select(StageArtifactRecord).where(StageArtifactRecord.artifact_type == "edition")
        )
        render_artifacts = list(
            session.scalars(
                select(StageArtifactRecord).where(StageArtifactRecord.artifact_type == "render")
            )
        )
        assert snapshot_artifact is not None and edition_artifact is not None
        assert (edition_artifact.id, snapshot_artifact.id, "input_snapshot") in roles
        assert all((ra.id, edition_artifact.id, "edition") in roles for ra in render_artifacts)

        # 构造一个孤儿中间 Artifact, 验证清理逻辑只删除无引用的旧中间产物
        from club_news.pipeline.stage_artifact import record_artifact

        orphan = record_artifact(
            session,
            artifact_type="classify",
            scope_key="inter:2026-08-11:classify",
            content_hash="deadbeef",
        )
        session.commit()
        orphan_id = orphan.id
        from datetime import timedelta as _td

        before = datetime.now(UTC) + _td(seconds=1)
        pruned = prune_stage_artifacts(session, before=before, dry_run=True)
        assert any(row.id == orphan_id for row in pruned)
        prune_stage_artifacts(session, before=before)
        session.commit()
        assert session.get(StageArtifactRecord, orphan_id) is None
        # 契约产物(input_snapshot/edition/render)仍然保留
        assert session.get(StageArtifactRecord, snapshot_artifact.id) is not None
        assert session.get(StageArtifactRecord, edition_artifact.id) is not None
        assert all(session.get(StageArtifactRecord, ra.id) is not None for ra in render_artifacts)
        assert session.scalar(select(func.count()).select_from(EditionRunRecord)) == 1
