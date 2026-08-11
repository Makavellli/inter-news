"""Type-safe configuration models for the news pipeline.

Static configuration (YAML) is the single source of truth. These models
validate schema version, field types, timezones, URLs and cross-file
references without reaching out to the network.
"""

from __future__ import annotations

from typing import Any, Literal
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from pydantic import BaseModel, ConfigDict, Field, HttpUrl, field_validator, model_validator

SourceType = Literal["rss", "webpage", "api", "social", "youtube", "web_search"]
SourceRole = Literal[
    "authority",
    "primary",
    "reporting",
    "discovery",
    "discovery_only",
    "transfer_authority",
    "media",
    "secondary",
]
VerificationStatus = Literal["pending", "verified", "blocked"]

EXPECTED_SCHEMA_VERSION = 1


class ClubNames(BaseModel):
    """Localized club names."""

    model_config = ConfigDict(extra="forbid")

    zh: str
    en: str
    official: str


class ClubConfig(BaseModel):
    """A football club configured by YAML."""

    model_config = ConfigDict(extra="forbid")

    id: str = Field(min_length=1, pattern=r"^[a-z0-9_-]+$")
    enabled: bool = True
    name: ClubNames
    country: str = Field(min_length=1)
    league: str = Field(min_length=1)
    timezone: str
    output_language: str = Field(min_length=1)
    aliases: list[str] = Field(default_factory=list)
    hashtags: list[str] = Field(default_factory=list)
    categories: list[str] = Field(default_factory=list)

    @field_validator("timezone")
    @classmethod
    def _validate_timezone(cls, value: str) -> str:
        try:
            ZoneInfo(value)
        except ZoneInfoNotFoundError as exc:
            raise ValueError(f"unknown timezone: {value}") from exc
        return value


class FetchSettings(BaseModel):
    """Safe defaults for source fetching; overridable per source."""

    model_config = ConfigDict(extra="forbid")

    interval_minutes: int = Field(default=30, ge=5, le=1440)
    timeout_seconds: int = Field(default=20, ge=1, le=120)
    max_retries: int = Field(default=2, ge=0, le=5)
    include_detail: bool = True


class SourceConfig(BaseModel):
    """A news source adapter configuration."""

    model_config = ConfigDict(extra="forbid")

    id: str = Field(min_length=1, pattern=r"^[a-z0-9_-]+$")
    club_id: str = Field(min_length=1, pattern=r"^[a-z0-9_-]+$")
    name: str = Field(min_length=1)
    type: SourceType
    homepage: HttpUrl | None = None
    feed_url: HttpUrl | None = None
    platform: str | None = None
    account: str | None = None
    channel: str | None = None
    roles: list[SourceRole] = Field(default_factory=list)
    priority: int = Field(default=0, ge=0, le=100)
    language: str | None = None
    enabled: bool = False
    verification_status: VerificationStatus = "pending"
    fetch: FetchSettings = Field(default_factory=FetchSettings)
    config: dict[str, Any] = Field(default_factory=dict)


class ReporterConfig(BaseModel):
    """A reporter/journalist dictionary entry."""

    model_config = ConfigDict(extra="forbid")

    id: str = Field(min_length=1, pattern=r"^[a-z0-9_-]+$")
    name: str = Field(min_length=1)
    aliases: list[str] = Field(default_factory=list)
    topics: list[str] = Field(default_factory=list)
    reliability: dict[str, float | None] = Field(default_factory=dict)
    verification_status: VerificationStatus = "pending"


class PublishThresholds(BaseModel):
    """Optional editorial thresholds; null means not yet calibrated."""

    model_config = ConfigDict(extra="forbid")

    main: float | None = None
    news: float | None = None
    brief: float | None = None
    headline: float | None = None
    body: float | None = None


class ConfidenceWeights(BaseModel):
    """Confidence weights by evidence strength."""

    model_config = ConfigDict(extra="forbid")

    official: float = 1.0
    two_independent: float = 0.93
    single_reported: float = 0.65
    unknown: float = 0.25
    conflict: float = 0.0


class ImportanceWeights(BaseModel):
    """Importance weights by story category."""

    model_config = ConfigDict(extra="forbid")

    official: float = 95.0
    transfer: float = 80.0
    injury: float = 85.0
    match: float = 70.0
    interview: float = 60.0
    training: float = 55.0
    social: float = 30.0
    other: float = 50.0


class ConfidenceRules(BaseModel):
    model_config = ConfigDict(extra="forbid")

    rules_version: str = Field(default="1", pattern=r"^\d+$")
    weights: ConfidenceWeights = Field(default_factory=ConfidenceWeights)
    publish_thresholds: PublishThresholds = Field(default_factory=PublishThresholds)


class ImportanceRules(BaseModel):
    model_config = ConfigDict(extra="forbid")

    rules_version: str = Field(default="1", pattern=r"^\d+$")
    weights: ImportanceWeights = Field(default_factory=ImportanceWeights)
    publish_thresholds: PublishThresholds = Field(default_factory=PublishThresholds)


class ScoringConfig(BaseModel):
    """Versioned confidence and importance scoring policy."""

    model_config = ConfigDict(extra="forbid")

    confidence: ConfidenceRules
    importance: ImportanceRules


class PathsConfig(BaseModel):
    """Runtime directories resolved from config; env vars may override."""

    model_config = ConfigDict(extra="forbid")

    data: str = Field(min_length=1)
    outputs: str = Field(min_length=1)


class JobConfig(BaseModel):
    """Daily job window and schedule settings."""

    model_config = ConfigDict(extra="forbid")

    timezone: str
    daily_run_at: str = Field(default="08:00", pattern=r"^\d{2}:\d{2}$")
    lookback_hours: int = Field(default=30, ge=1, le=168)
    max_runtime_minutes: int = Field(default=60, ge=1, le=1440)

    @field_validator("timezone")
    @classmethod
    def _validate_timezone(cls, value: str) -> str:
        try:
            ZoneInfo(value)
        except ZoneInfoNotFoundError as exc:
            raise ValueError(f"unknown timezone: {value}") from exc
        return value


class URLNormalizationRules(BaseModel):
    """URL normalization rule set."""

    model_config = ConfigDict(extra="forbid")

    tracking_params: list[str] = Field(
        default_factory=lambda: [
            "fbclid",
            "gclid",
            "utm_campaign",
            "utm_content",
            "utm_medium",
            "utm_source",
            "utm_term",
            "ref",
            "ref_src",
        ]
    )


class TextNormalizationRules(BaseModel):
    """Text normalization rule set."""

    model_config = ConfigDict(extra="forbid")

    normalize_unicode: bool = True
    collapse_whitespace: bool = True


class NormalizationConfig(BaseModel):
    """Versioned normalization rules for URL, time and text fields."""

    model_config = ConfigDict(extra="forbid")

    rules_version: str = Field(default="1", pattern=r"^\d+$")
    url: URLNormalizationRules = Field(default_factory=URLNormalizationRules)
    text: TextNormalizationRules = Field(default_factory=TextNormalizationRules)


class ClusteringConfig(BaseModel):
    """Versioned story clustering rules."""

    model_config = ConfigDict(extra="forbid")

    rules_version: str = Field(default="1", pattern=r"^\d+$")
    title_similarity_threshold: float = Field(default=0.78, ge=0.0, le=1.0)
    min_shared_tokens: int = Field(default=2, ge=1, le=10)
    stale_days: int = Field(default=7, ge=1, le=90)


class QualityTargets(BaseModel):
    """MVP quality targets used by the shadow-run evaluation."""

    model_config = ConfigDict(extra="forbid")

    recall: float = Field(default=0.90, ge=0.0, le=1.0)
    serious_errors: int = Field(default=0, ge=0)
    duplicate_story_rate: float = Field(default=0.05, ge=0.0, le=1.0)
    no_source_facts: int = Field(default=0, ge=0)
    job_success_rate: float = Field(default=0.95, ge=0.0, le=1.0)


class QualityConfig(BaseModel):
    """Shadow-run evaluation settings."""

    model_config = ConfigDict(extra="forbid")

    rules_version: str = Field(default="1", pattern=r"^\d+$")
    shadow_days: int = Field(default=14, ge=1, le=90)
    targets: QualityTargets = Field(default_factory=QualityTargets)


class CodexAIConfig(BaseModel):
    """Codex CLI 后端配置。"""

    model_config = ConfigDict(extra="forbid")

    command: str = "codex"
    model: str | None = None


class OpenAICompatAIConfig(BaseModel):
    """OpenAI 兼容 API 后端配置(DeepSeek/Kimi/OpenAI 等)。"""

    model_config = ConfigDict(extra="forbid")

    base_url: str = Field(min_length=1)
    api_key_env: str = Field(min_length=1)
    model: str = Field(min_length=1)
    timeout_seconds: float = Field(default=60.0, ge=1, le=600)
    temperature: float = Field(default=0.3, ge=0.0, le=2.0)
    max_tokens: int = Field(default=2048, ge=64, le=32768)


class PromptConfig(BaseModel):
    """注册表中的一个 Prompt: 声明版本、用途、Schema 与降级策略。"""

    model_config = ConfigDict(extra="forbid")

    version: str = "1"
    purpose: str = ""
    system_prompt: str = Field(default="", min_length=0)
    input_schema: dict[str, Any] = Field(default_factory=dict)
    output_schema: dict[str, Any] = Field(default_factory=dict)
    allowed_fact_statuses: list[str] = Field(default_factory=list)
    provider_requirements: list[str] = Field(default_factory=list)
    degradation_policy: str = "fail_fast"


class ModulePolicy(BaseModel):
    """Profile 内各模块的容量上限, None 表示不限制。"""

    model_config = ConfigDict(extra="forbid")

    headline: int | None = Field(default=None, ge=0)
    news: int | None = Field(default=None, ge=0)
    brief: int | None = Field(default=None, ge=0)


class EditionProfileConfig(BaseModel):
    """EditionProfile: 模块策略 + Prompt + 布局模板的组合预设。"""

    model_config = ConfigDict(extra="forbid")

    id: str = Field(min_length=1, pattern=r"^[a-z0-9_-]+$")
    version: str = "1"
    description: str = ""
    module_policy: ModulePolicy = Field(default_factory=ModulePolicy)
    prompt_profile: str | None = None
    layout_template: str = "daily-clean"
    channel_profile: str = "markdown-default"


class RenderTemplateTheme(BaseModel):
    """模板视觉主题; 只影响表达, 不携带任何事实。"""

    model_config = ConfigDict(extra="forbid")

    brand_title: str = "INTER DAILY"
    subtitle: str = ""
    colors: dict[str, str] = Field(default_factory=dict)


class RenderTemplateConfig(BaseModel):
    """渲染模板注册项: 支持格式、Renderer 与主题。"""

    model_config = ConfigDict(extra="forbid")

    id: str = Field(min_length=1, pattern=r"^[a-z0-9_-]+$")
    version: str = "1"
    description: str = ""
    formats: list[str] = Field(default_factory=list)
    renderer: str = "builtin"
    theme: RenderTemplateTheme = Field(default_factory=RenderTemplateTheme)


class EditorialConfig(BaseModel):
    """编辑策略配置: Profile 与渲染模板注册表。"""

    model_config = ConfigDict(extra="forbid")

    default_profile: str = "daily-default"
    profiles: list[EditionProfileConfig] = Field(default_factory=list)
    templates: list[RenderTemplateConfig] = Field(default_factory=list)


class AIConfig(BaseModel):
    """中文润色/语义能力后端选择。"""

    model_config = ConfigDict(extra="forbid")

    provider: Literal["mock", "codex", "openai_compat"] = "mock"
    target_language: str = Field(default="zh-CN", min_length=1)
    codex: CodexAIConfig = Field(default_factory=CodexAIConfig)
    openai_compat: OpenAICompatAIConfig | None = None


class AppConfig(BaseModel):
    """Top-level application configuration."""

    model_config = ConfigDict(extra="forbid")

    schema_version: int = EXPECTED_SCHEMA_VERSION
    status: Literal["draft", "active", "archived"] = "draft"
    environment: str = "development"
    default_club: str | None = None
    paths: PathsConfig
    job: JobConfig


class ConfigBundle(BaseModel):
    """All loaded YAML files combined into one validated bundle."""

    model_config = ConfigDict(extra="forbid")

    schema_version: int = EXPECTED_SCHEMA_VERSION
    app: AppConfig
    clubs: list[ClubConfig]
    sources: list[SourceConfig]
    reporters: list[ReporterConfig]
    scoring: ScoringConfig
    normalization: NormalizationConfig
    clustering: ClusteringConfig
    quality: QualityConfig
    ai: AIConfig
    editorial: EditorialConfig = Field(default_factory=EditorialConfig)
    prompts: dict[str, PromptConfig] = Field(default_factory=dict)

    @model_validator(mode="after")
    def _validate_cross_references(self) -> ConfigBundle:
        club_ids = {club.id for club in self.clubs}
        if not club_ids:
            raise ValueError("at least one club must be configured")

        if self.app.default_club is not None:
            if self.app.default_club not in club_ids:
                raise ValueError(f"default_club {self.app.default_club!r} is not configured")
            default_club = next(club for club in self.clubs if club.id == self.app.default_club)
            if not default_club.enabled:
                raise ValueError(f"default_club {self.app.default_club!r} must be enabled")

        source_ids: set[str] = set()
        for source in self.sources:
            if source.club_id not in club_ids:
                raise ValueError(
                    f"source {source.id!r} references unknown club_id {source.club_id!r}"
                )
            if source.id in source_ids:
                raise ValueError(f"duplicate source id: {source.id!r}")
            source_ids.add(source.id)

        reporter_ids: set[str] = set()
        for reporter in self.reporters:
            if reporter.id in reporter_ids:
                raise ValueError(f"duplicate reporter id: {reporter.id!r}")
            reporter_ids.add(reporter.id)

        profile_ids: set[str] = set()
        template_ids: set[str] = set()
        for profile in self.editorial.profiles:
            if profile.id in profile_ids:
                raise ValueError(f"duplicate edition profile id: {profile.id!r}")
            profile_ids.add(profile.id)
            if profile.layout_template not in template_ids and not any(
                template.id == profile.layout_template for template in self.editorial.templates
            ):
                raise ValueError(
                    f"profile {profile.id!r} references unknown template "
                    f"{profile.layout_template!r}"
                )
            if profile.prompt_profile is not None and profile.prompt_profile not in self.prompts:
                raise ValueError(
                    f"profile {profile.id!r} references unknown prompt {profile.prompt_profile!r}"
                )
        for template in self.editorial.templates:
            if template.id in template_ids:
                raise ValueError(f"duplicate render template id: {template.id!r}")
            template_ids.add(template.id)
        if self.editorial.default_profile not in profile_ids:
            raise ValueError(
                f"editorial.default_profile {self.editorial.default_profile!r} is not configured"
            )

        return self
