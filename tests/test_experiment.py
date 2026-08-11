"""实验模式: A/B 权重 Edition 与胜者写回测试。"""

from __future__ import annotations

from datetime import UTC, datetime
from pathlib import Path

import pytest
import yaml
from sqlalchemy import select
from sqlalchemy.orm import Session, sessionmaker

from club_news.config.loader import load_config
from club_news.config.overrides import apply_param_overrides, parse_override_spec
from club_news.domain.news import NewsItem
from club_news.pipeline.clusterer import cluster_stories
from club_news.pipeline.experiment import (
    _diff_modules,
    build_comparison_report,
    decide_experiment,
    run_experiment,
    write_comparison_report,
)
from club_news.pipeline.scorer import score_stories
from club_news.storage.db import create_engine, create_session_factory
from club_news.storage.migrations import upgrade_to_head
from club_news.storage.models import (
    EditionRunRecord,
    ExperimentRunRecord,
    RankDecisionRecord,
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


def _seed_pipeline(
    tmp_config_dir: Path,
    tmp_db_url: str,
    items: list[NewsItem],
) -> sessionmaker[Session]:
    upgrade_to_head(tmp_db_url)
    session_factory = create_session_factory(create_engine(tmp_db_url))
    with session_factory() as session:
        NewsItemRepository(session).upsert(items)
        session.commit()
    bundle = load_config(tmp_config_dir)
    with session_factory() as session:
        cluster_stories(session, club_id="inter", rules=bundle.clustering)
        score_stories(
            session,
            club_id="inter",
            rules=bundle.scoring,
            authority_source_ids={"inter_official_news"},
        )
        session.commit()
    return session_factory


def test_parse_and_apply_overrides(tmp_config_dir: Path) -> None:
    """覆盖说明解析并在深拷贝配置上生效, 非法路径报错。"""
    bundle = load_config(tmp_config_dir)
    spec = parse_override_spec(
        "ranking.weights.base_importance=0.30, ranking.weights.context_match=0.15"
    )
    assert spec == {
        "ranking.weights.base_importance": "0.30",
        "ranking.weights.context_match": "0.15",
    }
    variant = apply_param_overrides(bundle, spec)
    assert variant.ranking.weights["base_importance"] == 0.3
    assert variant.ranking.weights["context_match"] == 0.15
    assert bundle.ranking.weights["base_importance"] == 0.22  # 原配置不变
    with pytest.raises(ValueError, match="未知配置路径"):
        apply_param_overrides(bundle, {"ranking.weights.nope": "0.1"})


def test_run_experiment_creates_two_editions_same_snapshot(
    tmp_config_dir: Path, tmp_db_url: str, tmp_path: Path
) -> None:
    """同一输入快照产出 base/variant 两份 Edition, 规则版本并存。"""
    session_factory = _seed_pipeline(
        tmp_config_dir,
        tmp_db_url,
        [
            _item("inter_official_news", "a", "Official transfer", "Inter confirmed signing."),
            _item(
                "fcinternews", "b", "Transfer rumour", "Fabrizio Romano reports a rumour about C."
            ),
        ],
    )
    bundle = load_config(tmp_config_dir)
    outputs_root = tmp_path / "outputs"
    spec = {"ranking.weights.base_importance": "0.30"}
    with session_factory() as session:
        result = run_experiment(
            session,
            bundle=bundle,
            club_id="inter",
            business_date=DATE,
            outputs_root=outputs_root,
            override_spec=spec,
            authority_source_ids={"inter_official_news"},
        )
        session.commit()
        experiment_id = result.experiment_id

    with session_factory() as session:
        exp = session.get(ExperimentRunRecord, experiment_id)
        assert exp is not None
        assert exp.status == "running"
        assert exp.variant_weights["base_importance"] == 0.3
        editions = list(session.scalars(select(EditionRunRecord)))
        assert len(editions) == 2
        assert {e.profile_version for e in editions} == {
            f"exp-{experiment_id[:8]}-base",
            f"exp-{experiment_id[:8]}-variant",
        }
        assert len({e.input_snapshot_id for e in editions}) == 1  # 同一快照
        rules_versions = set(session.scalars(select(RankDecisionRecord.rules_version)))
        assert rules_versions == {exp.base_rules_version, exp.variant_rules_version}


def test_decide_and_write_back(tmp_config_dir: Path, tmp_db_url: str, tmp_path: Path) -> None:
    """裁决记录胜者; --write-back 把权重写回 ranking.yaml 并保留备份。"""
    session_factory = _seed_pipeline(
        tmp_config_dir,
        tmp_db_url,
        [_item("inter_official_news", "a", "Official transfer", "Inter confirmed signing.")],
    )
    bundle = load_config(tmp_config_dir)
    outputs_root = tmp_path / "outputs"
    with session_factory() as session:
        result = run_experiment(
            session,
            bundle=bundle,
            club_id="inter",
            business_date=DATE,
            outputs_root=outputs_root,
            override_spec={"ranking.weights.base_importance": "0.30"},
            authority_source_ids={"inter_official_news"},
        )
        session.commit()

    # 临时 ranking.yaml 用于写回
    ranking_path = tmp_path / "config" / "ranking.yaml"
    ranking_path.parent.mkdir(parents=True, exist_ok=True)
    ranking_path.write_text(
        yaml.safe_dump(
            {
                "schema_version": 1,
                "status": "draft",
                "rules_version": "1",
                "weights": {"base_importance": 0.22, "context_match": 0.2},
            },
            allow_unicode=True,
        ),
        encoding="utf-8",
    )

    with session_factory() as session:
        decide_experiment(
            session,
            experiment_id=result.experiment_id,
            winner="variant",
            operator="tester",
            reason="更好",
            ranking_path=ranking_path,
            write_back=True,
        )
        session.commit()
        exp = session.get(ExperimentRunRecord, result.experiment_id)
        assert exp is not None
        assert exp.status == "decided"
        assert exp.winner == "variant"
        assert exp.decided_by == "tester"

    updated = yaml.safe_load(ranking_path.read_text(encoding="utf-8"))
    assert updated["weights"]["base_importance"] == 0.3
    backups = list(tmp_path.glob("config/ranking.bak-*.yaml"))
    assert len(backups) == 1


def test_diff_modules_reports_added_removed_reordered() -> None:
    """模块差异识别仅 variant/仅 base/顺序变化。"""
    base: list[dict[str, object]] = [
        {
            "module_id": "transfer_radar",
            "items": [
                {"story_id": "s1", "title": "A", "position": 1, "content_priority": 1.0},
                {"story_id": "s2", "title": "B", "position": 2, "content_priority": 0.5},
            ],
        },
        {
            "module_id": "match_center",
            "items": [
                {"story_id": "s3", "title": "C", "position": 1, "content_priority": 0.8},
            ],
        },
    ]
    variant: list[dict[str, object]] = [
        {
            "module_id": "transfer_radar",
            "items": [
                {"story_id": "s2", "title": "B", "position": 1, "content_priority": 0.9},
                {"story_id": "s4", "title": "D", "position": 2, "content_priority": 0.4},
            ],
        },
    ]
    diffs = {d["module_id"]: d for d in _diff_modules(base, variant)}
    transfer = diffs["transfer_radar"]
    assert transfer["added"] == [("s4", "D")]
    assert transfer["removed"] == [("s1", "A")]
    assert transfer["reordered"] == [("s2", "B", 2, 1)]
    assert diffs["match_center"]["removed"] == [("s3", "C")]
    assert diffs["match_center"]["variant_count"] == 0


def test_comparison_report_written(tmp_config_dir: Path, tmp_db_url: str, tmp_path: Path) -> None:
    """run 后可生成对比报告文件, 内容包含双方 Edition 与裁决表单。"""
    session_factory = _seed_pipeline(
        tmp_config_dir,
        tmp_db_url,
        [
            _item("inter_official_news", "a", "Official transfer", "Inter confirmed signing."),
            _item(
                "fcinternews", "b", "Transfer rumour", "Fabrizio Romano reports a rumour about C."
            ),
        ],
    )
    bundle = load_config(tmp_config_dir)
    outputs_root = tmp_path / "outputs"
    with session_factory() as session:
        result = run_experiment(
            session,
            bundle=bundle,
            club_id="inter",
            business_date=DATE,
            outputs_root=outputs_root,
            override_spec={"ranking.weights.base_importance": "0.30"},
            authority_source_ids={"inter_official_news"},
        )
        session.commit()
        path = write_comparison_report(
            session, experiment_id=result.experiment_id, outputs_root=outputs_root
        )
        session.commit()
        assert path.is_file()
        report = build_comparison_report(session, experiment_id=result.experiment_id)

    assert result.experiment_id in report
    assert result.base_edition_id in report
    assert result.variant_edition_id in report
    assert "## 模块差异" in report
    assert "## 人工裁决" in report
    assert "--write-back" in report
    assert path.parent.name == result.experiment_id
