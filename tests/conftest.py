"""Shared fixtures for configuration and database tests."""

from __future__ import annotations

import gc
import shutil
import uuid
from collections.abc import Iterator
from pathlib import Path

import pytest
import yaml

REPO_ROOT = Path(__file__).resolve().parents[1]


def pytest_sessionfinish() -> None:
    """会话兜底清扫: 删除历史遗留的 .pytest-tmp-* 目录(句柄延迟释放时可能残留)。"""
    gc.collect()
    for stale in REPO_ROOT.glob(".pytest-tmp-*"):
        shutil.rmtree(stale, ignore_errors=True)


@pytest.fixture()
def tmp_path() -> Iterator[Path]:
    """沙箱内可写的临时目录: 放于仓库 .pytest-tmp-<uuid> 下, 用后即删, 不入 Git。"""
    root = REPO_ROOT / f".pytest-tmp-{uuid.uuid4().hex[:12]}"
    root.mkdir(parents=True, exist_ok=True)
    yield root
    # Windows 下未关闭的 SQLite/文件句柄会阻止删除, 先回收再尽力清理
    gc.collect()
    shutil.rmtree(root, ignore_errors=True)


def write_yaml(path: Path, data: dict[str, object]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(yaml.safe_dump(data, allow_unicode=True, sort_keys=False), encoding="utf-8")


@pytest.fixture()
def repo_config_dir() -> Path:
    return REPO_ROOT / "config"


@pytest.fixture()
def tmp_config_dir(tmp_path: Path) -> Path:
    root = tmp_path / "config"
    write_yaml(
        root / "app.yaml",
        {
            "schema_version": 1,
            "status": "draft",
            "environment": "test",
            "default_club": "inter",
            "paths": {"data": str(tmp_path / "data"), "outputs": str(tmp_path / "outputs")},
            "job": {
                "timezone": "Asia/Shanghai",
                "daily_run_at": "08:00",
                "lookback_hours": 30,
                "max_runtime_minutes": 60,
            },
        },
    )
    write_yaml(
        root / "clubs.yaml",
        {
            "schema_version": 1,
            "status": "draft",
            "clubs": [
                {
                    "id": "inter",
                    "enabled": True,
                    "name": {
                        "zh": "国际米兰",
                        "en": "Inter Milan",
                        "official": "FC Internazionale Milano",
                    },
                    "country": "IT",
                    "league": "Serie A",
                    "timezone": "Europe/Rome",
                    "output_language": "zh-CN",
                    "aliases": ["Inter"],
                }
            ],
        },
    )
    write_yaml(
        root / "sources.yaml",
        {
            "schema_version": 1,
            "status": "draft",
            "sources": [
                {
                    "id": "inter_official_news",
                    "club_id": "inter",
                    "name": "Inter Official Website",
                    "type": "webpage",
                    "homepage": "https://www.inter.it/en/news",
                    "roles": ["authority", "primary"],
                    "priority": 100,
                    "enabled": True,
                    "verification_status": "verified",
                    "config": {"api_key": "secret-value"},
                },
                {
                    "id": "fcinternews",
                    "club_id": "inter",
                    "name": "FCInterNews",
                    "type": "rss",
                    "feed_url": "https://www.fcinternews.it/rss/",
                    "priority": 85,
                    "enabled": True,
                    "verification_status": "verified",
                },
            ],
        },
    )
    write_yaml(
        root / "reporters.yaml",
        {
            "schema_version": 1,
            "status": "draft",
            "reporters": [
                {
                    "id": "fabrizio_romano",
                    "name": "Fabrizio Romano",
                    "aliases": ["Romano"],
                    "topics": ["transfer"],
                    "reliability": {"transfer": None},
                    "verification_status": "pending",
                }
            ],
        },
    )
    write_yaml(
        root / "scoring.yaml",
        {
            "schema_version": 1,
            "status": "draft",
            "confidence": {
                "rules_version": "1",
                "weights": {
                    "official": 1.0,
                    "two_independent": 0.93,
                    "single_reported": 0.65,
                    "unknown": 0.25,
                    "conflict": 0.0,
                },
                "publish_thresholds": {"main": 0.9, "news": 0.7, "brief": 0.5},
            },
            "importance": {
                "rules_version": "1",
                "weights": {
                    "official": 95,
                    "transfer": 80,
                    "injury": 85,
                    "other": 50,
                },
                "publish_thresholds": {"headline": 85, "body": 65, "brief": 45},
            },
        },
    )
    write_yaml(
        root / "prompts.yaml",
        {
            "schema_version": 1,
            "status": "draft",
            "prompts": {
                "polish.zh.v1": {
                    "version": "1",
                    "purpose": "测试润色",
                    "system_prompt": "你是国际米兰中文新闻编辑。",
                    "provider_requirements": ["mock"],
                    "degradation_policy": "fail_fast",
                }
            },
        },
    )
    write_yaml(
        root / "editorial.yaml",
        {
            "schema_version": 1,
            "status": "draft",
            "default_profile": "daily-default",
            "profiles": [
                {
                    "id": "daily-default",
                    "version": "1",
                    "description": "测试默认",
                    "module_policy": {"headline": 1, "news": 10, "brief": 20},
                    "prompt_profile": "polish.zh.v1",
                    "layout_template": "daily-clean",
                    "channel_profile": "markdown-default",
                },
                {
                    "id": "transfer-radar",
                    "version": "1",
                    "description": "测试转会雷达",
                    "module_policy": {"news": 15, "brief": 10},
                    "module_capacity": {"transfer_radar": 5, "official_alert": 3},
                    "prompt_profile": "polish.zh.v1",
                    "layout_template": "daily-clean",
                    "channel_profile": "markdown-default",
                },
            ],
            "modules": [
                {
                    "id": "official_alert",
                    "label": "官宣速递",
                    "boost_contexts": [],
                    "min_tier": "P1",
                },
                {
                    "id": "transfer_radar",
                    "label": "转会雷达",
                    "boost_contexts": ["transfer_window"],
                    "min_tier": "P2",
                },
                {
                    "id": "match_center",
                    "label": "比赛中心",
                    "boost_contexts": ["matchday"],
                    "min_tier": "P1",
                },
                {"id": "general_news", "label": "综合新闻", "boost_contexts": [], "min_tier": "P3"},
            ],
            "category_to_module": {
                "official": "official_alert",
                "transfer": "transfer_radar",
                "match": "match_center",
                "general": "general_news",
            },
            "templates": [
                {
                    "id": "daily-clean",
                    "version": "1",
                    "description": "测试模板",
                    "formats": ["markdown", "html"],
                    "renderer": "builtin",
                    "theme": {
                        "brand_title": "INTER DAILY",
                        "subtitle": "国际米兰每日新闻",
                        "colors": {},
                    },
                }
            ],
        },
    )

    write_yaml(
        root / "normalization.yaml",
        {
            "schema_version": 1,
            "status": "draft",
            "rules_version": "1",
            "url": {
                "tracking_params": ["fbclid", "utm_source", "utm_medium"],
            },
            "text": {"normalize_unicode": True, "collapse_whitespace": True},
        },
    )

    write_yaml(
        root / "clustering.yaml",
        {
            "schema_version": 1,
            "status": "draft",
            "rules_version": "1",
            "title_similarity_threshold": 0.78,
            "min_shared_tokens": 2,
            "stale_days": 7,
        },
    )

    write_yaml(
        root / "quality.yaml",
        {
            "schema_version": 1,
            "status": "draft",
            "rules_version": "1",
            "shadow_days": 14,
            "targets": {
                "recall": 0.90,
                "serious_errors": 0,
                "duplicate_story_rate": 0.05,
                "no_source_facts": 0,
                "job_success_rate": 0.95,
            },
        },
    )

    write_yaml(
        root / "classification.yaml",
        {
            "schema_version": 1,
            "status": "draft",
            "rules_version": "1",
            "default_category": "general",
            "default_team_scope": "first_team",
            "categories": [
                {"id": "official", "label": "官宣", "keywords": ["official", "signed"]},
                {"id": "transfer", "label": "转会", "keywords": ["transfer", "signing", "fee"]},
                {"id": "match", "label": "比赛", "keywords": ["match", "lineup", "result"]},
                {"id": "availability", "label": "伤病", "keywords": ["injur"]},
                {"id": "general", "label": "综合", "keywords": []},
            ],
            "team_scopes": [
                {"id": "first_team", "keywords": []},
                {"id": "primavera", "keywords": ["primavera"]},
            ],
        },
    )
    write_yaml(
        root / "contexts.yaml",
        {
            "schema_version": 1,
            "status": "draft",
            "rules_version": "1",
            "regular_context_id": "regular_day",
            "regular_weight": 0.5,
            "strong_threshold": 0.5,
            "contexts": [
                {
                    "id": "transfer_window",
                    "label": "转会窗口",
                    "default_weight": 0.0,
                    "signals": [
                        {
                            "type": "story_density",
                            "category": "transfer",
                            "min_count": 2,
                            "weight": 0.8,
                        },
                        {"type": "manual", "weight": 1.0},
                    ],
                },
                {"id": "matchday", "label": "比赛日", "default_weight": 0.0, "signals": []},
                {"id": "pre_match", "label": "赛前", "default_weight": 0.0, "signals": []},
                {"id": "post_match", "label": "赛后", "default_weight": 0.0, "signals": []},
                {
                    "id": "international_break",
                    "label": "国家队窗口",
                    "default_weight": 0.0,
                    "signals": [],
                },
                {"id": "regular_day", "label": "常规日", "default_weight": 0.5, "signals": []},
            ],
        },
    )
    write_yaml(
        root / "ranking.yaml",
        {
            "schema_version": 1,
            "status": "draft",
            "rules_version": "1",
            "tier_order": ["P0", "P1", "P2", "P3", "HOLD"],
            "weights": {
                "base_importance": 0.22,
                "context_match": 0.2,
                "urgency": 0.15,
                "freshness": 0.12,
                "delta_novelty": 0.1,
                "team_scope": 0.1,
                "fan_interest": 0.06,
                "diversity_adjustment": 0.05,
            },
            "freshness": {"half_life_hours": 24},
            "team_scope_weights": {"first_team": 1.0, "primavera": 0.6},
            "default_fan_interest": 0.5,
            "strong_rules": [
                {
                    "id": "official_transfer_p0",
                    "category": "transfer",
                    "official": True,
                    "tier": "P0",
                },
                {
                    "id": "low_confidence_rumor_hold_headline",
                    "module": "headline",
                    "confidence_lt": 0.5,
                    "tier": "HOLD",
                },
            ],
        },
    )
    write_yaml(
        root / "transfers.yaml",
        {
            "schema_version": 1,
            "status": "draft",
            "rules_version": "1",
            "claim_keywords": {
                "interest": ["interested", "keen", "target"],
                "agreement": ["agreement", "agreed", "done deal"],
                "bid": ["bid", "offer"],
                "medical": ["medical"],
                "official": ["official", "confirmed", "announced"],
                "negative": ["denies", "denied", "ruled out"],
            },
            "stage_by_claim": {
                "interest": "rumor",
                "agreement": "agreement",
                "bid": "bid",
                "medical": "travel_medical",
                "official": "official",
                "negative": "refuted",
            },
            "probability": {
                "model_version": "1",
                "base_by_stage": {
                    "rumor": 0.15,
                    "agreement": 0.65,
                    "travel_medical": 0.75,
                    "official": 1.0,
                    "refuted": 0.0,
                    "stalled": 0.1,
                    "aborted": 0.05,
                    "aborted_external": 0.05,
                },
                "independent_origin_boost": 0.05,
                "max_origins_boost": 3,
                "conflict_penalty": 0.2,
                "freshness_half_life_hours": 72,
                "interval_margin": 0.15,
            },
        },
    )
    write_yaml(
        root / "reliability.yaml",
        {
            "schema_version": 1,
            "status": "draft",
            "rules_version": "1",
            "model_version": "1",
            "default_prior_alpha": 1.0,
            "default_prior_beta": 1.0,
            "evaluation_windows_days": [7, 30],
            "min_sample_size": 5,
            "min_effective_samples": 2,
            "interval_confidence": 0.9,
            "outcome_weights": {
                "confirmed": 1.0,
                "partially_confirmed": 0.7,
                "refuted": 0.0,
                "fabricated_or_unfounded": 0.0,
                "aborted_external": None,
                "changed_after_report": None,
                "expired_unknown": None,
                "superseded": None,
            },
        },
    )
    write_yaml(
        root / "match.yaml",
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
        root / "wechat.yaml",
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
        root / "ai.yaml",
        {
            "schema_version": 1,
            "status": "draft",
            "provider": "mock",
            "target_language": "zh-CN",
            "codex": {"command": "codex", "model": None},
            "openai_compat": {
                "base_url": "https://api.deepseek.com",
                "api_key_env": "DEEPSEEK_API_KEY",
                "model": "deepseek-chat",
                "timeout_seconds": 60,
                "temperature": 0.3,
                "max_tokens": 2048,
            },
        },
    )
    return root


@pytest.fixture()
def tmp_db_url(tmp_path: Path) -> str:
    return f"sqlite:///{(tmp_path / 'club_news.db').as_posix()}"
