"""Type-safe configuration models for the news pipeline.

Static configuration (YAML) is the single source of truth. These models
validate schema version, field types, timezones, URLs and cross-file
references without reaching out to the network.
"""

from __future__ import annotations

from typing import Annotated, Any, Literal, TypedDict
from urllib.parse import urlsplit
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
    publisher_confidence: dict[str, Annotated[float, Field(ge=0.0, le=1.0)]] = Field(
        default_factory=dict
    )

    @model_validator(mode="after")
    def _validate_publisher_confidence(self) -> ConfidenceRules:
        if any(
            value > self.weights.single_reported for value in self.publisher_confidence.values()
        ):
            raise ValueError("publisher_confidence must not exceed weights.single_reported")
        return self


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
    max_story_span_hours: float = Field(default=24.0, gt=0, le=168)
    allow_same_source_fuzzy_merge: bool = False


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


class ModelTokenLimits(TypedDict):
    context_tokens: int
    output_tokens: int


DEFAULT_OUTPUT_TOKEN_LIMIT = 32_768
_DEEPSEEK_FLASH_LIMITS: ModelTokenLimits = {"context_tokens": 1_048_576, "output_tokens": 393_216}
MODEL_TOKEN_LIMITS: dict[str, dict[str, ModelTokenLimits]] = {
    "generativelanguage.googleapis.com": {
        "gemini-4-hydrogen": {"context_tokens": 1_048_576, "output_tokens": 65_536},
    },
    "api.deepseek.com": {
        # 当前项目使用的旧别名实测由官方端点路由到 deepseek-flash。
        "deepseek-chat": _DEEPSEEK_FLASH_LIMITS,
        "deepseek-flash": _DEEPSEEK_FLASH_LIMITS,
        "deepseek-v4-flash": _DEEPSEEK_FLASH_LIMITS,
        "deepseek-v4-pro": _DEEPSEEK_FLASH_LIMITS,
    },
}


class OpenAICompatAIConfig(BaseModel):
    """OpenAI 兼容 API 后端配置(DeepSeek/Kimi/OpenAI 等)。"""

    model_config = ConfigDict(extra="forbid")

    base_url: str = Field(min_length=1)
    api_key_env: str = Field(min_length=1)
    model: str = Field(min_length=1)
    timeout_seconds: float = Field(default=60.0, ge=1, le=600)
    temperature: float = Field(default=0.3, ge=0.0, le=2.0)
    max_tokens: int = Field(default=2048, ge=64)

    @property
    def token_limits(self) -> ModelTokenLimits | None:
        host = urlsplit(self.base_url).hostname or ""
        return MODEL_TOKEN_LIMITS.get(host, {}).get(self.model)

    @model_validator(mode="after")
    def _validate_output_tokens(self) -> OpenAICompatAIConfig:
        limits = self.token_limits
        maximum = limits["output_tokens"] if limits else DEFAULT_OUTPUT_TOKEN_LIMIT
        if self.max_tokens > maximum:
            raise ValueError(f"{self.model} 的请求输出上限不能超过 {maximum} token")
        return self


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
    module_capacity: dict[str, Annotated[int, Field(ge=0)] | None] = Field(default_factory=dict)
    require_all_modules: bool = False
    prompt_profile: str | None = None
    layout_template: str = "daily-clean"
    channel_profile: str = "markdown-default"


class ContentModuleConfig(BaseModel):
    """内容模块注册项: 标签、被哪些 Context 提升、最小层级。"""

    model_config = ConfigDict(extra="forbid")

    id: str = Field(min_length=1, pattern=r"^[a-z0-9_-]+$")
    label: str = ""
    boost_contexts: list[str] = Field(default_factory=list)
    min_tier: str = "P3"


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


class CoveragePolicy(BaseModel):
    """跨期事件选稿, 仅影响新冻结稿件。"""

    model_config = ConfigDict(extra="forbid")
    enabled: bool = False
    history_days: int = Field(default=7, ge=1, le=30)
    prompt_id: str = "coverage.plan.v1"
    module_by_kind: dict[str, str] = Field(default_factory=dict)
    new_development_keywords: list[str] = Field(default_factory=list)


class EditorialConfig(BaseModel):
    """编辑策略配置: Profile、内容模块、分类映射与渲染模板注册表。"""

    model_config = ConfigDict(extra="forbid")

    default_profile: str = "daily-default"
    profiles: list[EditionProfileConfig] = Field(default_factory=list)
    modules: list[ContentModuleConfig] = Field(default_factory=list)
    category_to_module: dict[str, str] = Field(default_factory=dict)
    templates: list[RenderTemplateConfig] = Field(default_factory=list)
    headline_min_confidence: float = Field(default=0.9, ge=0.0, le=1.0)
    headline_required_keywords: list[str] = Field(default_factory=list)
    primary_subject_only: bool = False
    coverage: CoveragePolicy = Field(default_factory=CoveragePolicy)


class CategoryRule(BaseModel):
    """Story 分类规则: 关键词命中即归入该类别。"""

    model_config = ConfigDict(extra="forbid")

    id: str = Field(min_length=1, pattern=r"^[a-z0-9_-]+$")
    label: str = ""
    keywords: list[str] = Field(default_factory=list)
    # 正文级专用关键词: 命中才在正文匹配; 缺省时正文沿用 keywords。
    # 用于把 contract/deal/out/return 等弱信号词限制在标题级, 避免正文误归类。
    content_keywords: list[str] | None = None


class TeamScopeRule(BaseModel):
    """球队范围规则: 关键词命中即归入该范围。"""

    model_config = ConfigDict(extra="forbid")

    id: str = Field(min_length=1, pattern=r"^[a-z0-9_-]+$")
    keywords: list[str] = Field(default_factory=list)


class ClassificationConfig(BaseModel):
    """StoryClassification 确定性规则配置。"""

    model_config = ConfigDict(extra="forbid")

    rules_version: str = "1"
    categories: list[CategoryRule] = Field(default_factory=list)
    team_scopes: list[TeamScopeRule] = Field(default_factory=list)
    default_category: str = "general"
    default_team_scope: str = "first_team"
    # 官方来源 + 标题命中续约词 -> 归入官宣, 避免 "contract extension" 误入转会。
    renewal_keywords: list[str] = Field(default_factory=list)


class ContextSignal(BaseModel):
    """Editorial Context 的确定性信号。"""

    model_config = ConfigDict(extra="forbid")

    type: Literal["story_density", "manual"] = "story_density"
    category: str | None = None
    min_count: int = Field(default=1, ge=1)
    weight: float = Field(default=0.5, ge=0.0, le=1.0)


class EditorialContextConfig(BaseModel):
    """一个可叠加情境的目录项与信号权重。"""

    model_config = ConfigDict(extra="forbid")

    id: str = Field(min_length=1, pattern=r"^[a-z0-9_-]+$")
    label: str = ""
    default_weight: float = Field(default=0.0, ge=0.0, le=1.0)
    signals: list[ContextSignal] = Field(default_factory=list)


class ContextsConfig(BaseModel):
    """Editorial Context 目录与规则版本。"""

    model_config = ConfigDict(extra="forbid")

    rules_version: str = "1"
    regular_context_id: str = "regular_day"
    regular_weight: float = Field(default=0.5, ge=0.0, le=1.0)
    strong_threshold: float = Field(default=0.5, ge=0.0, le=1.0)
    contexts: list[EditorialContextConfig] = Field(default_factory=list)


class StrongRule(BaseModel):
    """Ranking 强规则: 命中即指定层级, 优先于分项计算。"""

    model_config = ConfigDict(extra="forbid")

    id: str = Field(min_length=1, pattern=r"^[a-z0-9_-]+$")
    description: str = ""
    category: str | None = None
    module: str | None = None
    official: bool | None = None
    confidence_lt: float | None = Field(default=None, ge=0.0, le=1.0)
    confidence_gte: float | None = Field(default=None, ge=0.0, le=1.0)
    tier: str = Field(min_length=1)


class FreshnessConfig(BaseModel):
    """新鲜度衰减参数。"""

    model_config = ConfigDict(extra="forbid")

    half_life_hours: float = Field(default=24.0, gt=0)


class RankingConfig(BaseModel):
    """RankDecision 规则: 层级、分项权重、球队范围与强规则。"""

    model_config = ConfigDict(extra="forbid")

    rules_version: str = "1"
    tier_order: list[str] = Field(default_factory=lambda: ["P0", "P1", "P2", "P3", "HOLD"])
    weights: dict[str, float] = Field(default_factory=dict)
    freshness: FreshnessConfig = Field(default_factory=FreshnessConfig)
    team_scope_weights: dict[str, float] = Field(default_factory=dict)
    strong_rules: list[StrongRule] = Field(default_factory=list)
    default_fan_interest: float = Field(default=0.5, ge=0.0, le=1.0)


class ProbabilityConfig(BaseModel):
    """转会概率模型: 阶段基准、来源加成、冲突惩罚与区间。"""

    model_config = ConfigDict(extra="forbid")

    model_version: str = "1"
    base_by_stage: dict[str, float] = Field(default_factory=dict)
    independent_origin_boost: float = Field(default=0.05, ge=0.0, le=0.5)
    max_origins_boost: int = Field(default=3, ge=0, le=10)
    conflict_penalty: float = Field(default=0.2, ge=0.0, le=1.0)
    freshness_half_life_hours: float = Field(default=72.0, gt=0)
    interval_margin: float = Field(default=0.15, ge=0.0, le=0.5)


class TransferRules(BaseModel):
    """Transfer Case/Claim 抽取与概率规则。"""

    model_config = ConfigDict(extra="forbid")

    rules_version: str = "1"
    claim_keywords: dict[str, list[str]] = Field(default_factory=dict)
    stage_by_claim: dict[str, str] = Field(default_factory=dict)
    probability: ProbabilityConfig = Field(default_factory=ProbabilityConfig)


class MatchConfig(BaseModel):
    """比赛/国家队结构化数据规则: 开球前后 Context 窗口与权重。"""

    model_config = ConfigDict(extra="forbid")

    rules_version: str = "1"
    pre_match_hours: float = Field(default=6.0, ge=0, le=168)
    post_match_hours: float = Field(default=12.0, ge=0, le=168)
    pre_match_weight: float = Field(default=0.7, ge=0.0, le=1.0)
    matchday_weight: float = Field(default=0.9, ge=0.0, le=1.0)
    post_match_weight: float = Field(default=0.8, ge=0.0, le=1.0)
    callup_context_weight: float = Field(default=0.6, ge=0.0, le=1.0)


class ReliabilityRules(BaseModel):
    """Reporter/Organization 可靠度: 先验、窗口、最小样本与 Outcome 权重。"""

    model_config = ConfigDict(extra="forbid")

    rules_version: str = "1"
    model_version: str = "1"
    default_prior_alpha: float = Field(default=1.0, ge=0.1, le=100)
    default_prior_beta: float = Field(default=1.0, ge=0.1, le=100)
    evaluation_windows_days: list[int] = Field(default_factory=lambda: [7, 30, 90])
    min_sample_size: int = Field(default=5, ge=1)
    min_effective_samples: int = Field(default=3, ge=1)
    interval_confidence: float = Field(default=0.9, ge=0.5, le=0.99)
    # None 表示该 Outcome 不进入可靠度样本(中性/不重复计分)
    outcome_weights: dict[str, float | None] = Field(default_factory=dict)


WechatReviewMode = Literal["off", "observe", "enforce", "auto_edit"]


class AIConfig(BaseModel):
    """中文润色/语义能力后端选择。"""

    model_config = ConfigDict(extra="forbid")

    provider: Literal["mock", "codex", "openai_compat"] = "mock"
    target_language: str = Field(default="zh-CN", min_length=1)
    codex: CodexAIConfig = Field(default_factory=CodexAIConfig)
    openai_compat: OpenAICompatAIConfig | None = None
    default_max_tokens: int | None = Field(default=None, ge=64)
    connections: dict[str, OpenAICompatAIConfig] = Field(default_factory=dict)
    translation_connection: str | None = None
    review_connection: str | None = None
    review_fallback_connection: str | None = None
    review_additional_fallbacks: list[str] = Field(default_factory=list, max_length=3)
    wechat_review: WechatReviewMode = "off"

    @model_validator(mode="after")
    def _validate_connections(self) -> AIConfig:
        if self.default_max_tokens is not None:
            if self.provider != "openai_compat" or self.openai_compat is None:
                raise ValueError("仅可为默认 OpenAI 兼容模型配置输出上限")
            self.openai_compat = OpenAICompatAIConfig.model_validate(
                {**self.openai_compat.model_dump(), "max_tokens": self.default_max_tokens}
            )
        for name in (self.translation_connection, self.review_connection):
            if name is not None and name not in self.connections:
                raise ValueError(f"未知模型连接: {name}")
        fallback = self.review_fallback_connection
        if fallback == "$default":
            if self.provider != "openai_compat" or self.openai_compat is None:
                raise ValueError("备用审稿默认模型必须是 OpenAI 兼容 API")
        elif fallback is not None and fallback not in self.connections:
            raise ValueError(f"未知备用审稿连接: {fallback}")
        if fallback is not None and self.for_wechat_review() == self.for_review_fallback():
            raise ValueError("备用审稿模型须与主审稿连接不同")
        if self.review_additional_fallbacks and not fallback:
            raise ValueError("请先配置第一备用审稿连接")
        seen = [self.for_wechat_review(), self.for_review_fallback()]
        for name in self.review_additional_fallbacks:
            if name not in self.connections:
                raise ValueError(f"未知备用审稿连接: {name}")
            if self.connections[name] in seen:
                raise ValueError(f"审稿连接重复: {name}")
            seen.append(self.connections[name])
        return self

    def for_translation(self) -> AIConfig:
        if self.translation_connection is None:
            return self
        return self.model_copy(
            update={
                "provider": "openai_compat",
                "openai_compat": self.connections[self.translation_connection],
            }
        )

    def for_wechat_review(self) -> OpenAICompatAIConfig | None:
        if self.review_connection is not None:
            return self.connections[self.review_connection]
        return self.openai_compat if self.provider == "openai_compat" else None

    def for_review_fallback(self) -> OpenAICompatAIConfig | None:
        if self.review_fallback_connection == "$default":
            return self.openai_compat
        return self.connections.get(self.review_fallback_connection or "")


class WechatArticleDefaults(BaseModel):
    """微信公众号草稿文章默认字段(不包含事实, 只控制发布元数据)。"""

    model_config = ConfigDict(extra="forbid")

    author: str = "梅阿查信使"
    digest: str | None = None
    content_source_url: str | None = None
    need_open_comment: bool = True
    only_fans_can_comment: bool = False


class WechatTypography(BaseModel):
    """公众号标题/正文的视觉字号, 不参与事实或排序决策。"""

    model_config = ConfigDict(extra="forbid")

    headline_title_size: float = Field(default=22, ge=12, le=36)
    article_title_size: float = Field(default=20, ge=12, le=36)
    headline_body_size: float = Field(default=16, ge=12, le=24)
    article_body_size: float = Field(default=15.4, ge=12, le=24)


class WechatCardPolicy(BaseModel):
    """分享卡片选取 Edition 中的新闻标题, 不重新生成事实。"""

    model_config = ConfigDict(extra="forbid")

    include_date: bool = False
    title_max_chars: int = Field(default=64, ge=24, le=64)
    title_max_items: int = Field(default=2, ge=1, le=3)
    digest_max_chars: int = Field(default=120, ge=40, le=120)
    digest_max_items: int = Field(default=3, ge=1, le=6)
    item_max_chars: int = Field(default=36, ge=12, le=64)
    confirmed_labels: list[str] = Field(default_factory=lambda: ["官方已确认"])


class WechatConfig(BaseModel):
    """微信公众号草稿箱接入配置; 密钥只引用环境变量名, 不落盘。"""

    model_config = ConfigDict(extra="forbid")

    enabled: bool = True
    app_id_env: str = Field(default="WECHAT_APP_ID", min_length=1)
    app_secret_env: str = Field(default="WECHAT_APP_SECRET", min_length=1)
    api_base_url: str = Field(default="https://api.weixin.qq.com", min_length=1)
    template_path: str = Field(
        default="wechat/meazza_post_wechat_template_refine_v4.html", min_length=1
    )
    issue_title: str = Field(default="梅阿查来信", min_length=1)
    issue_intro: str = "国际米兰每日新闻精选"
    issue_no: str = "001"
    draft_title_prefix: str = ""
    card: WechatCardPolicy = Field(default_factory=WechatCardPolicy)
    typography: WechatTypography = Field(default_factory=WechatTypography)
    upload_inline_images: bool = True
    cover_image_url: str | None = None
    auto_push: bool = False
    draft_first: bool = False
    pending_review_prefix: str = Field(default="【待复核】", min_length=1, max_length=12)
    recovery_enabled: bool = True
    recovery_delays_seconds: list[int] = Field(default_factory=lambda: [60, 180, 600], max_length=5)
    reconciliation_grace_seconds: int = Field(default=60, ge=1, le=3600)

    @field_validator("recovery_delays_seconds")
    @classmethod
    def _validate_recovery_delays(cls, values: list[int]) -> list[int]:
        if not values or any(value < 1 or value > 86400 for value in values):
            raise ValueError("补推间隔须为 1 到 86400 秒, 至少配置一次")
        return values

    # 正式发布闸门: draft=只允许推草稿(wechat publish 拒绝执行); manual=允许人工触发正式发布。
    # 不提供全自动群发模式, 见 ADR-0020。
    publish_mode: Literal["draft", "manual"] = "draft"
    publish_poll_interval_seconds: float = Field(default=3.0, ge=1.0, le=60.0)
    publish_poll_timeout_seconds: float = Field(default=120.0, ge=10.0, le=600.0)
    request_timeout_seconds: float = Field(default=30.0, ge=1.0, le=300.0)
    token_cache_seconds: int = Field(default=7100, ge=60, le=7200)
    defaults: WechatArticleDefaults = Field(default_factory=WechatArticleDefaults)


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
    classification: ClassificationConfig = Field(default_factory=ClassificationConfig)
    contexts: ContextsConfig = Field(default_factory=ContextsConfig)
    ranking: RankingConfig = Field(default_factory=RankingConfig)
    transfers: TransferRules = Field(default_factory=TransferRules)
    reliability: ReliabilityRules = Field(default_factory=ReliabilityRules)
    match: MatchConfig = Field(default_factory=MatchConfig)
    wechat: WechatConfig = Field(default_factory=WechatConfig)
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

        module_ids = {module.id for module in self.editorial.modules}
        if len(module_ids) != len(self.editorial.modules):
            raise ValueError("duplicate editorial module id")
        if set(self.editorial.coverage.module_by_kind.values()) - module_ids:
            raise ValueError("coverage.module_by_kind references unknown module")
        for profile in self.editorial.profiles:
            unknown_modules = set(profile.module_capacity) - module_ids - {"headline"}
            if unknown_modules:
                raise ValueError(f"profile {profile.id!r} has unknown modules: {unknown_modules}")
            if profile.require_all_modules and profile.module_capacity:
                missing = module_ids - set(profile.module_capacity)
                if missing:
                    raise ValueError(f"profile {profile.id!r} is missing modules: {missing}")
        unknown_publishers = set(self.scoring.confidence.publisher_confidence) - source_ids
        if unknown_publishers:
            raise ValueError(
                f"publisher_confidence references unknown sources: {unknown_publishers}"
            )
        category_ids = {category.id for category in self.classification.categories}
        for category, module_id in self.editorial.category_to_module.items():
            if category not in category_ids:
                raise ValueError(f"category_to_module references unknown category {category!r}")
            if module_id not in module_ids:
                raise ValueError(f"category_to_module references unknown module {module_id!r}")
        context_ids = {context.id for context in self.contexts.contexts}
        if self.contexts.regular_context_id not in context_ids:
            raise ValueError(
                "contexts.regular_context_id "
                f"{self.contexts.regular_context_id!r} is not configured"
            )
        for module in self.editorial.modules:
            unknown = [ctx for ctx in module.boost_contexts if ctx not in context_ids]
            if unknown:
                raise ValueError(f"module {module.id!r} references unknown contexts: {unknown}")

        return self
