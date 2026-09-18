"""Phase 12: EditionProfile/Prompt/模板注册表与多模板渲染测试。"""

from __future__ import annotations

import json
from datetime import UTC, datetime
from pathlib import Path

import pytest
from sqlalchemy import select
from sqlalchemy.orm import Session, sessionmaker

from club_news.ai.polish import resolve_polish_system_prompt
from club_news.config.loader import ConfigLoadError, load_config
from club_news.domain.news import NewsItem
from club_news.pipeline.clusterer import cluster_stories
from club_news.pipeline.compose import compose_edition, render_edition_artifact
from club_news.pipeline.provenance import analyze_provenance
from club_news.pipeline.scorer import score_stories
from club_news.storage.db import create_engine, create_session_factory
from club_news.storage.migrations import upgrade_to_head
from club_news.storage.models import EditionRunRecord
from club_news.storage.repository import NewsItemRepository
from tests.conftest import write_yaml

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
        analyze_provenance(session, club_id="inter", reporters=bundle.reporters)
        score_stories(
            session,
            club_id="inter",
            rules=bundle.scoring,
            authority_source_ids={"inter_official_news"},
        )
        session.commit()
    return session_factory


def test_two_templates_same_edition_same_facts(
    tmp_config_dir: Path, tmp_db_url: str, tmp_path: Path
) -> None:
    """同一 Edition 用两套模板渲染: Story/Fact/Source 引用完全一致, 只有视觉不同。"""
    session_factory = _seed_pipeline(
        tmp_config_dir,
        tmp_db_url,
        [
            _item("inter_official_news", "a", "Official Inter signing", "Official signing done."),
            _item("fcinternews", "b", "Romano reports transfer", "Fee agreed per Romano."),
        ],
    )
    bundle = load_config(tmp_config_dir)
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
        edition_id = edition.id

    with session_factory() as session:
        clean = render_edition_artifact(
            session,
            edition_id=edition_id,
            outputs_root=outputs_root,
            formats=("html",),
            template_id="daily-clean",
            templates=bundle.editorial.templates,
        )["html"]
        navy = render_edition_artifact(
            session,
            edition_id=edition_id,
            outputs_root=outputs_root,
            formats=("html",),
            template_id="inter-navy",
            templates=bundle.editorial.templates,
        )["html"]
        session.commit()

    clean_html = clean.read_text(encoding="utf-8")
    navy_html = navy.read_text(encoding="utf-8")
    # 视觉与品牌不同
    assert "INTER DAILY" in clean_html
    assert "FORZA INTER" in navy_html
    assert clean_html != navy_html
    # 事实引用完全一致: 两模板含相同来源链接且不出现额外链接
    assert clean_html.count("https://example.com/") == 2
    assert navy_html.count("https://example.com/") == 2
    assert "Official Inter signing" in clean_html
    assert "Official Inter signing" in navy_html
    assert "Romano reports transfer" in clean_html
    assert "Romano reports transfer" in navy_html


def test_default_template_and_manifest(
    tmp_config_dir: Path, tmp_db_url: str, tmp_path: Path
) -> None:
    """未指定模板时稳定使用默认模板, 并写出清单。"""
    session_factory = _seed_pipeline(
        tmp_config_dir,
        tmp_db_url,
        [_item("inter_official_news", "a", "Official Inter signing", "Official signing done.")],
    )
    bundle = load_config(tmp_config_dir)
    outputs_root = tmp_path / "outputs"
    with session_factory() as session:
        edition = compose_edition(
            session,
            club_id="inter",
            business_date=DATE,
            outputs_root=outputs_root,
            config_hash="cfg-1",
        )
        paths = render_edition_artifact(
            session,
            edition_id=edition.id,
            outputs_root=outputs_root,
            formats=("markdown", "html"),
            templates=bundle.editorial.templates,
        )
        session.commit()
        edition_id = edition.id

    html_path = paths["html"]
    assert "daily-clean" in html_path.name
    manifest = json.loads((html_path.parent.parent / "manifest.json").read_text(encoding="utf-8"))
    assert manifest["edition_id"] == edition_id
    assert manifest["profile_id"] == "daily-default"
    assert manifest["input_snapshot_id"]
    assert len(manifest["files"]) == 2
    assert all(item["content_hash"] for item in manifest["files"])


def test_unknown_template_rejected(tmp_config_dir: Path, tmp_db_url: str, tmp_path: Path) -> None:
    """未注册模板必须报错, 不允许静默降级。"""
    session_factory = _seed_pipeline(
        tmp_config_dir,
        tmp_db_url,
        [_item("inter_official_news", "a", "Official Inter signing", "Official signing done.")],
    )
    bundle = load_config(tmp_config_dir)
    outputs_root = tmp_path / "outputs"
    with session_factory() as session:
        edition = compose_edition(
            session,
            club_id="inter",
            business_date=DATE,
            outputs_root=outputs_root,
            config_hash="cfg-1",
        )
        with pytest.raises(ValueError, match="unknown render template"):
            render_edition_artifact(
                session,
                edition_id=edition.id,
                outputs_root=outputs_root,
                formats=("html",),
                template_id="not-registered",
                templates=bundle.editorial.templates,
            )


def test_prompt_change_creates_new_edition_version(
    tmp_config_dir: Path, tmp_db_url: str, tmp_path: Path
) -> None:
    """更换写作 Prompt(profile_version 变化)生成新 Edition 版本, 不覆盖旧版本。"""
    session_factory = _seed_pipeline(
        tmp_config_dir,
        tmp_db_url,
        [_item("inter_official_news", "a", "Official Inter signing", "Official signing done.")],
    )
    outputs_root = tmp_path / "outputs"
    with session_factory() as session:
        compose_edition(
            session,
            club_id="inter",
            business_date=DATE,
            outputs_root=outputs_root,
            profile_id="daily-default",
            profile_version="1",
            config_hash="cfg-1",
        )
        compose_edition(
            session,
            club_id="inter",
            business_date=DATE,
            outputs_root=outputs_root,
            profile_id="daily-default",
            profile_version="2",
            config_hash="cfg-2",
        )
        session.commit()

    with session_factory() as session:
        rows = list(
            session.scalars(
                select(EditionRunRecord).where(EditionRunRecord.profile_id == "daily-default")
            )
        )
        assert {row.profile_version for row in rows} == {"1", "2"}
        assert len(rows) == 2


def test_prompt_registry_resolution(tmp_config_dir: Path) -> None:
    """Prompt 注册表返回配置值, 缺失时回退内置默认。"""
    bundle = load_config(tmp_config_dir)
    resolved = resolve_polish_system_prompt(bundle.prompts, "polish.zh.v1")
    assert "国际米兰中文新闻编辑" in resolved
    fallback = resolve_polish_system_prompt({}, "polish.zh.v1")
    assert "title_zh" in fallback


def test_editorial_config_cross_references_rejected(tmp_path: Path) -> None:
    """editorial.yaml 引用未知模板/Prompt 时配置校验失败。"""
    write_yaml(
        tmp_path / "app.yaml",
        {
            "schema_version": 1,
            "status": "draft",
            "environment": "test",
            "default_club": "inter",
            "paths": {"data": "data", "outputs": "outputs"},
            "job": {"timezone": "Asia/Shanghai", "daily_run_at": "08:00"},
        },
    )
    write_yaml(
        tmp_path / "clubs.yaml",
        {
            "schema_version": 1,
            "status": "draft",
            "clubs": [
                {
                    "id": "inter",
                    "enabled": True,
                    "name": {"zh": "国际米兰", "en": "Inter", "official": "Inter"},
                    "country": "IT",
                    "league": "Serie A",
                    "timezone": "Europe/Rome",
                    "output_language": "zh-CN",
                }
            ],
        },
    )
    write_yaml(
        tmp_path / "sources.yaml",
        {
            "schema_version": 1,
            "status": "draft",
            "sources": [
                {
                    "id": "inter_official_news",
                    "club_id": "inter",
                    "name": "Inter Official",
                    "type": "webpage",
                    "roles": ["authority"],
                    "enabled": True,
                }
            ],
        },
    )
    write_yaml(
        tmp_path / "reporters.yaml",
        {"schema_version": 1, "status": "draft", "reporters": []},
    )
    write_yaml(
        tmp_path / "prompts.yaml",
        {"schema_version": 1, "status": "draft", "prompts": {}},
    )
    configs: list[tuple[str, dict[str, object]]] = [
        (
            "scoring",
            {
                "confidence": {"rules_version": "1", "weights": {}},
                "importance": {"rules_version": "1", "weights": {}},
            },
        ),
        ("normalization", {"rules_version": "1", "url": {}, "text": {}}),
        ("clustering", {"rules_version": "1"}),
        ("quality", {"rules_version": "1", "shadow_days": 14, "targets": {}}),
        ("ai", {"provider": "mock", "target_language": "zh-CN"}),
    ]
    for name, data in configs:
        payload = {"schema_version": 1, "status": "draft"}
        payload.update(data)
        write_yaml(tmp_path / f"{name}.yaml", payload)
    write_yaml(
        tmp_path / "classification.yaml",
        {
            "schema_version": 1,
            "status": "draft",
            "rules_version": "1",
            "default_category": "general",
            "default_team_scope": "first_team",
            "categories": [{"id": "general", "keywords": []}],
            "team_scopes": [{"id": "first_team", "keywords": []}],
        },
    )
    write_yaml(
        tmp_path / "contexts.yaml",
        {
            "schema_version": 1,
            "status": "draft",
            "rules_version": "1",
            "regular_context_id": "regular_day",
            "regular_weight": 0.5,
            "strong_threshold": 0.5,
            "contexts": [
                {"id": "regular_day", "label": "常规日", "default_weight": 0.5, "signals": []}
            ],
        },
    )
    write_yaml(
        tmp_path / "ranking.yaml",
        {
            "schema_version": 1,
            "status": "draft",
            "rules_version": "1",
            "tier_order": ["P0", "P1", "P2", "P3", "HOLD"],
            "weights": {},
            "freshness": {"half_life_hours": 24},
            "team_scope_weights": {},
            "strong_rules": [],
        },
    )
    write_yaml(
        tmp_path / "reliability.yaml",
        {
            "schema_version": 1,
            "status": "draft",
            "rules_version": "1",
            "model_version": "1",
            "default_prior_alpha": 1.0,
            "default_prior_beta": 1.0,
            "evaluation_windows_days": [30],
            "min_sample_size": 5,
            "min_effective_samples": 3,
            "interval_confidence": 0.9,
            "outcome_weights": {"confirmed": 1.0, "refuted": 0.0},
        },
    )
    write_yaml(
        tmp_path / "match.yaml",
        {
            "schema_version": 1,
            "status": "draft",
            "rules_version": "1",
            "pre_match_hours": 6.0,
            "post_match_hours": 12.0,
            "pre_match_weight": 0.7,
            "matchday_weight": 0.9,
            "post_match_weight": 0.8,
            "callup_context_weight": 0.6,
        },
    )
    write_yaml(
        tmp_path / "transfers.yaml",
        {
            "schema_version": 1,
            "status": "draft",
            "rules_version": "1",
            "claim_keywords": {"official": ["official", "announced"]},
            "stage_by_claim": {"official": "official"},
            "probability": {
                "model_version": "1",
                "base_by_stage": {"official": 1.0},
                "independent_origin_boost": 0.05,
                "max_origins_boost": 3,
                "conflict_penalty": 0.2,
                "freshness_half_life_hours": 72,
                "interval_margin": 0.15,
            },
        },
    )
    write_yaml(
        tmp_path / "wechat.yaml",
        {
            "schema_version": 1,
            "status": "draft",
            "enabled": True,
            "app_id_env": "WECHAT_APP_ID",
            "app_secret_env": "WECHAT_APP_SECRET",
            "api_base_url": "https://api.weixin.qq.com",
            "template_path": "wechat/meazza_post_wechat_template_refine_v2.html",
            "issue_title": "梅阿查来信",
            "issue_intro": "国际米兰每日新闻精选",
            "issue_no": "001",
            "upload_inline_images": True,
            "cover_image_url": None,
            "request_timeout_seconds": 30.0,
            "token_cache_seconds": 7100,
            "defaults": {
                "author": "梅阿查信使",
                "digest": "蓝黑世界, 每日送达。",
                "content_source_url": None,
                "need_open_comment": True,
                "only_fans_can_comment": False,
            },
        },
    )
    write_yaml(
        tmp_path / "editorial.yaml",
        {
            "schema_version": 1,
            "status": "draft",
            "default_profile": "daily-default",
            "profiles": [
                {
                    "id": "daily-default",
                    "version": "1",
                    "layout_template": "missing-template",
                    "prompt_profile": "missing-prompt",
                }
            ],
            "templates": [],
        },
    )
    with pytest.raises(ConfigLoadError, match="unknown template"):
        load_config(tmp_path)
