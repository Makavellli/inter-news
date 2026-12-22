"""本地控制台的模型连接与任务分配。"""

from __future__ import annotations

import hashlib
import os
import re
import tempfile
from pathlib import Path
from threading import Lock
from typing import Any, get_args
from urllib.parse import urlsplit

import yaml
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy.orm import Session

from club_news.config.loader import AI_MODELS_FILE, load_config
from club_news.config.models import (
    DEFAULT_OUTPUT_TOKEN_LIMIT,
    MODEL_TOKEN_LIMITS,
    AIConfig,
    OpenAICompatAIConfig,
    WechatReviewMode,
)
from club_news.storage.models import AuditEventRecord

_write_lock = Lock()


class ModelSettings(BaseModel):
    model_config = ConfigDict(extra="forbid")

    version: str = Field(min_length=64, max_length=64)
    connections: dict[str, OpenAICompatAIConfig] = Field(max_length=40)
    default_max_tokens: int | None = Field(default=None, ge=64)
    translation_connection: str | None = None
    review_connection: str | None = None
    review_fallback_connection: str | None = None
    review_additional_fallbacks: list[str] = Field(default_factory=list, max_length=3)
    wechat_review: WechatReviewMode


def _version(base: bytes, task_config: bytes) -> str:
    return hashlib.sha256(base + b"\x00" + task_config).hexdigest()


def _read_optional(path: Path) -> bytes:
    try:
        return path.read_bytes()
    except FileNotFoundError:
        return b""


def settings_view(ai: AIConfig, version: str) -> dict[str, Any]:
    default = ai.openai_compat if ai.provider == "openai_compat" else None
    return {
        "version": version,
        "connections": {name: value.model_dump() for name, value in ai.connections.items()},
        "credentials": {
            name: bool(os.environ.get(value.api_key_env)) for name, value in ai.connections.items()
        },
        "default_provider": ai.provider,
        "default_model": default.model if default else ai.provider,
        "default_max_tokens": default.max_tokens if default else None,
        "default_token_limits": default.token_limits if default else None,
        "model_token_limits": MODEL_TOKEN_LIMITS,
        "fallback_output_token_limit": DEFAULT_OUTPUT_TOKEN_LIMIT,
        "default_credential": bool(default and os.environ.get(default.api_key_env)),
        "translation_connection": ai.translation_connection,
        "review_connection": ai.review_connection,
        "review_fallback_connection": ai.review_fallback_connection,
        "review_additional_fallbacks": ai.review_additional_fallbacks,
        "wechat_review": ai.wechat_review,
        "available_review_modes": get_args(WechatReviewMode),
    }


def read_model_settings(config_dir: Path) -> dict[str, Any]:
    with _write_lock:
        version = _version(
            (config_dir / "ai.yaml").read_bytes(), _read_optional(config_dir / AI_MODELS_FILE)
        )
        return settings_view(load_config(config_dir).ai, version)


def _api_origin(url: str) -> tuple[str | None, int]:
    parts = urlsplit(url)
    return parts.hostname, parts.port or (443 if parts.scheme == "https" else 80)


def validate_connection(connection: OpenAICompatAIConfig, current: AIConfig) -> None:
    parts = urlsplit(connection.base_url)
    if (
        parts.scheme != "https"
        or not parts.hostname
        or parts.username
        or parts.password
        or parts.query
        or parts.fragment
        or "\\" in connection.base_url
        or any(character.isspace() for character in connection.base_url)
    ):
        raise ValueError("模型 API 地址必须是无内嵌凭据、查询参数或片段的 HTTPS URL")
    if not re.fullmatch(r"[A-Z][A-Z0-9_]*_API_KEY", connection.api_key_env):
        raise ValueError("密钥环境变量名须使用大写字母、数字、下划线, 以 _API_KEY 结尾")
    configured = list(current.connections.values())
    if current.openai_compat:
        configured.append(current.openai_compat)
    for existing in configured:
        if existing.api_key_env == connection.api_key_env and _api_origin(
            existing.base_url
        ) != _api_origin(connection.base_url):
            raise ValueError("同一个密钥环境变量不能用于不同 API 地址. 请为新服务配置独立变量")


class ModelSettingsConflict(ValueError):
    pass


def save_model_settings(
    config_dir: Path, session: Session, settings: ModelSettings, actor: str
) -> dict[str, Any]:
    path = config_dir / AI_MODELS_FILE
    base_path = config_dir / "ai.yaml"
    with _write_lock:
        base, raw = base_path.read_bytes(), _read_optional(path)
        if settings.version != _version(base, raw):
            raise ModelSettingsConflict("模型配置已变化, 请加载最新配置后再保存")
        bundle = load_config(config_dir)
        current = bundle.ai
        changes = settings.model_dump(exclude={"version"})
        if "default_max_tokens" not in settings.model_fields_set:
            changes.pop("default_max_tokens")
        if "review_fallback_connection" not in settings.model_fields_set:
            changes.pop("review_fallback_connection")
        if "review_additional_fallbacks" not in settings.model_fields_set:
            changes.pop("review_additional_fallbacks")
        proposed = AIConfig.model_validate(
            {
                **current.model_dump(),
                "openai_compat": yaml.safe_load(base).get("openai_compat"),
                **changes,
            }
        )
        for name, connection in proposed.connections.items():
            if not re.fullmatch(r"[\w .-]{1,48}", name) or name != name.strip():
                raise ValueError("连接名称须为 1 到 48 个字母、数字、汉字、空格或 ._-")
            validate_connection(connection, current)
            validate_connection(connection, proposed)
        effective_review = proposed.for_wechat_review()
        if proposed.wechat_review != "off" and effective_review is None:
            raise ValueError("启用公众号审稿前, 请选择可用的 OpenAI 兼容连接")
        saved = {
            "schema_version": bundle.schema_version,
            "status": "draft",
            **settings.model_dump(mode="json", exclude={"version"}),
        }
        saved["review_fallback_connection"] = proposed.review_fallback_connection
        saved["review_additional_fallbacks"] = proposed.review_additional_fallbacks
        if proposed.default_max_tokens is None:
            saved.pop("default_max_tokens")
        else:
            saved["default_max_tokens"] = proposed.default_max_tokens
        encoded = yaml.safe_dump(saved, allow_unicode=True, sort_keys=False).encode("utf-8")
        if encoded == raw:
            return settings_view(current, settings.version)
        before = settings_view(current, settings.version)
        after = settings_view(proposed, _version(base, encoded))
        fields = (
            "version",
            "connections",
            "default_max_tokens",
            "translation_connection",
            "review_connection",
            "review_fallback_connection",
            "review_additional_fallbacks",
            "wechat_review",
        )
        audit = AuditEventRecord(
            actor=actor,
            action="config.ai.update",
            target_type="config",
            target_id=AI_MODELS_FILE,
            before={key: before[key] for key in fields},
            after={key: after[key] for key in fields},
        )
        session.add(audit)
        session.flush()
        with tempfile.NamedTemporaryFile(dir=path.parent, suffix=".tmp", delete=False) as stream:
            temp_path = Path(stream.name)
            stream.write(encoded)
        try:
            if _version(base_path.read_bytes(), _read_optional(path)) != settings.version:
                raise ModelSettingsConflict("模型配置已变化, 请加载最新配置后再保存")
            temp_path.replace(path)
            session.commit()
        finally:
            temp_path.unlink(missing_ok=True)
        return after
