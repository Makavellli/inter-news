"""Load and validate the YAML configuration bundle."""

from __future__ import annotations

import os
from pathlib import Path
from typing import Any

import yaml
from pydantic import ValidationError

from club_news.config.models import (
    EXPECTED_SCHEMA_VERSION,
    AIConfig,
    AppConfig,
    ClassificationConfig,
    ClubConfig,
    ClusteringConfig,
    ConfigBundle,
    ContextsConfig,
    EditorialConfig,
    MatchConfig,
    NormalizationConfig,
    PromptConfig,
    QualityConfig,
    RankingConfig,
    ReliabilityRules,
    ReporterConfig,
    ScoringConfig,
    SourceConfig,
    TransferRules,
    WechatConfig,
)

CONFIG_FILES: dict[str, str] = {
    "app": "app.yaml",
    "clubs": "clubs.yaml",
    "sources": "sources.yaml",
    "reporters": "reporters.yaml",
    "scoring": "scoring.yaml",
    "normalization": "normalization.yaml",
    "clustering": "clustering.yaml",
    "quality": "quality.yaml",
    "ai": "ai.yaml",
    "prompts": "prompts.yaml",
    "editorial": "editorial.yaml",
    "classification": "classification.yaml",
    "contexts": "contexts.yaml",
    "ranking": "ranking.yaml",
    "transfers": "transfers.yaml",
    "reliability": "reliability.yaml",
    "match": "match.yaml",
    "wechat": "wechat.yaml",
}
AI_MODELS_FILE = "ai-models.yaml"
AI_MODEL_FIELDS = {
    "connections",
    "translation_connection",
    "review_connection",
    "review_fallback_connection",
    "review_additional_fallbacks",
    "wechat_review",
    "default_max_tokens",
}


class ConfigLoadError(Exception):
    """Raised when configuration cannot be loaded or validated."""


def _load_yaml_file(path: Path) -> dict[str, Any]:
    try:
        with path.open("r", encoding="utf-8") as handle:
            data = yaml.safe_load(handle)
    except yaml.YAMLError as exc:
        raise ConfigLoadError(f"{path}: invalid YAML: {exc}") from exc
    if not isinstance(data, dict):
        raise ConfigLoadError(f"{path}: top-level YAML value must be a mapping")
    return data


def _apply_env_overrides(app_data: dict[str, Any]) -> dict[str, Any]:
    """Only runtime environment, paths and secret references may come from env."""
    if os.getenv("CLUB_NEWS_ENV"):
        app_data["environment"] = os.environ["CLUB_NEWS_ENV"]
    if os.getenv("CLUB_NEWS_DATA_DIR"):
        app_data.setdefault("paths", {})["data"] = os.environ["CLUB_NEWS_DATA_DIR"]
    if os.getenv("CLUB_NEWS_OUTPUT_DIR"):
        app_data.setdefault("paths", {})["outputs"] = os.environ["CLUB_NEWS_OUTPUT_DIR"]
    return app_data


def _strip_meta(data: dict[str, Any]) -> dict[str, Any]:
    return {key: value for key, value in data.items() if key not in {"schema_version", "status"}}


def _format_validation_error(exc: ValidationError) -> str:
    parts: list[str] = []
    for error in exc.errors():
        location = ".".join(str(part) for part in error["loc"])
        parts.append(f"{location}: {error['msg']}")
    return "; ".join(parts)


def load_config(config_dir: str | Path = "config") -> ConfigBundle:
    """Load every YAML file from ``config_dir`` and validate the bundle."""
    root = Path(config_dir)
    loaded: dict[str, Any] = {}
    versions: set[int] = set()

    for key, filename in CONFIG_FILES.items():
        path = root / filename
        if not path.is_file():
            raise ConfigLoadError(f"missing config file: {path}")
        data = _load_yaml_file(path)
        if "schema_version" not in data:
            raise ConfigLoadError(f"{path}: missing schema_version")
        try:
            versions.add(int(data["schema_version"]))
        except (TypeError, ValueError) as exc:
            raise ConfigLoadError(f"{path}: schema_version must be an integer") from exc
        loaded[key] = data

    if len(versions) != 1:
        raise ConfigLoadError(f"schema_version mismatch across files: {sorted(versions)}")
    version = versions.pop()
    if version != EXPECTED_SCHEMA_VERSION:
        raise ConfigLoadError(
            f"unsupported schema_version {version}, expected {EXPECTED_SCHEMA_VERSION}"
        )

    coverage_path = root / "coverage.yaml"
    if coverage_path.is_file():
        coverage_data = _load_yaml_file(coverage_path)
        if coverage_data.get("schema_version") != version:
            raise ConfigLoadError(f"{coverage_path}: schema_version mismatch")
        if "coverage" in loaded["editorial"]:
            raise ConfigLoadError("coverage policy must have a single configuration source")
        loaded["editorial"]["coverage"] = _strip_meta(coverage_data)

    ai_models_path = root / AI_MODELS_FILE
    if set(loaded["ai"]) & AI_MODEL_FIELDS:
        raise ConfigLoadError("模型任务设置请写入 ai-models.yaml")
    if ai_models_path.is_file():
        task_data = _load_yaml_file(ai_models_path)
        if task_data.get("schema_version") != version:
            raise ConfigLoadError(f"{ai_models_path}: schema_version mismatch")
        task_config = _strip_meta(task_data)
        if set(task_config) - AI_MODEL_FIELDS:
            raise ConfigLoadError(
                "ai-models.yaml 仅接受默认输出上限、连接、任务分配和公众号审稿模式"
            )
        loaded["ai"].update(task_config)

    try:
        return ConfigBundle(
            schema_version=version,
            app=AppConfig(**_apply_env_overrides(loaded["app"])),
            clubs=[ClubConfig(**item) for item in loaded["clubs"].get("clubs", [])],
            sources=[SourceConfig(**item) for item in loaded["sources"].get("sources", [])],
            reporters=[ReporterConfig(**item) for item in loaded["reporters"].get("reporters", [])],
            scoring=ScoringConfig(**_strip_meta(loaded["scoring"])),
            normalization=NormalizationConfig(**_strip_meta(loaded["normalization"])),
            clustering=ClusteringConfig(**_strip_meta(loaded["clustering"])),
            quality=QualityConfig(**_strip_meta(loaded["quality"])),
            ai=AIConfig(**_strip_meta(loaded["ai"])),
            editorial=EditorialConfig(**_strip_meta(loaded["editorial"])),
            classification=ClassificationConfig(**_strip_meta(loaded["classification"])),
            contexts=ContextsConfig(**_strip_meta(loaded["contexts"])),
            ranking=RankingConfig(**_strip_meta(loaded["ranking"])),
            transfers=TransferRules(**_strip_meta(loaded["transfers"])),
            reliability=ReliabilityRules(**_strip_meta(loaded["reliability"])),
            match=MatchConfig(**_strip_meta(loaded["match"])),
            wechat=WechatConfig(**_strip_meta(loaded["wechat"])),
            prompts={
                prompt_id: PromptConfig(**prompt)
                for prompt_id, prompt in loaded["prompts"].get("prompts", {}).items()
            },
        )
    except ValidationError as exc:
        raise ConfigLoadError(_format_validation_error(exc)) from exc
