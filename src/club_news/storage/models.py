"""SQLAlchemy models for runtime run records (no news business tables yet)."""

from __future__ import annotations

import enum
import uuid
from datetime import UTC, datetime
from typing import Any

from sqlalchemy import (
    JSON,
    Boolean,
    DateTime,
    Float,
    ForeignKey,
    Integer,
    MetaData,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy.engine import Dialect
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column
from sqlalchemy.types import TypeDecorator

NAMING_CONVENTION = {
    "ix": "ix_%(column_0_label)s",
    "uq": "uq_%(table_name)s_%(column_0_name)s",
    "ck": "ck_%(table_name)s_%(constraint_name)s",
    "fk": "fk_%(table_name)s_%(column_0_name)s_%(referred_table_name)s",
    "pk": "pk_%(table_name)s",
}


class Base(DeclarativeBase):
    metadata = MetaData(naming_convention=NAMING_CONVENTION)


def utcnow() -> datetime:
    """Timezone-aware UTC now used as the default for timestamps."""
    return datetime.now(UTC)


def new_id() -> str:
    return str(uuid.uuid4())


class UTCDateTime(TypeDecorator[datetime]):
    """Store UTC as naive SQLite datetime and restore tzinfo on read."""

    impl = DateTime
    cache_ok = True

    def process_bind_param(self, value: datetime | None, dialect: Dialect) -> datetime | None:
        if value is None:
            return None
        if value.tzinfo is None:
            raise ValueError("naive datetime is not allowed")
        return value.astimezone(UTC).replace(tzinfo=None)

    def process_result_value(self, value: datetime | None, dialect: Dialect) -> datetime | None:
        if value is None:
            return None
        return value.replace(tzinfo=UTC)


class ErrorCategory(enum.StrEnum):
    CONFIG = "config"
    NETWORK = "network"
    PARSE = "parse"
    STORAGE = "storage"
    AI = "ai"
    RENDER = "render"
    POLICY = "policy"
    INTERNAL = "internal"


class JobStatus(enum.StrEnum):
    PENDING = "pending"
    RUNNING = "running"
    SUCCESS = "success"
    PARTIAL_SUCCESS = "partial_success"
    DEGRADED = "degraded"
    FAILED = "failed"
    CANCELLED = "cancelled"


class StageStatus(enum.StrEnum):
    PENDING = "pending"
    RUNNING = "running"
    SUCCESS = "success"
    SKIPPED = "skipped"
    FAILED = "failed"


class SourceStatus(enum.StrEnum):
    PENDING = "pending"
    RUNNING = "running"
    SUCCESS = "success"
    SKIPPED = "skipped"
    FAILED = "failed"


class JobRun(Base):
    """One daily pipeline run."""

    __tablename__ = "job_runs"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    club_id: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    config_version: Mapped[str] = mapped_column(String(32), nullable=False)
    config_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    trigger: Mapped[str] = mapped_column(String(32), nullable=False, default="manual")
    status: Mapped[str] = mapped_column(
        String(24), nullable=False, index=True, default=JobStatus.PENDING.value
    )
    started_at: Mapped[datetime | None] = mapped_column(UTCDateTime(), nullable=True)
    finished_at: Mapped[datetime | None] = mapped_column(UTCDateTime(), nullable=True)
    heartbeat_at: Mapped[datetime | None] = mapped_column(UTCDateTime(), nullable=True)
    error_category: Mapped[str | None] = mapped_column(String(24), nullable=True)
    error_message: Mapped[str | None] = mapped_column(Text, nullable=True)
    data: Mapped[dict[str, Any]] = mapped_column(JSON, nullable=False, default=dict)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime(), nullable=False, default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(
        UTCDateTime(), nullable=False, default=utcnow, onupdate=utcnow
    )


class StageRun(Base):
    """One pipeline stage within a job run."""

    __tablename__ = "stage_runs"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    job_run_id: Mapped[str] = mapped_column(
        ForeignKey("job_runs.id", ondelete="CASCADE"), nullable=False, index=True
    )
    stage: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    ordering: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    status: Mapped[str] = mapped_column(
        String(24), nullable=False, default=StageStatus.PENDING.value
    )
    started_at: Mapped[datetime | None] = mapped_column(UTCDateTime(), nullable=True)
    finished_at: Mapped[datetime | None] = mapped_column(UTCDateTime(), nullable=True)
    error_category: Mapped[str | None] = mapped_column(String(24), nullable=True)
    error_message: Mapped[str | None] = mapped_column(Text, nullable=True)
    stats: Mapped[dict[str, Any]] = mapped_column(JSON, nullable=False, default=dict)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime(), nullable=False, default=utcnow)


class SourceRun(Base):
    """One source fetch attempt within a job run."""

    __tablename__ = "source_runs"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    job_run_id: Mapped[str] = mapped_column(
        ForeignKey("job_runs.id", ondelete="CASCADE"), nullable=False, index=True
    )
    source_id: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    club_id: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    status: Mapped[str] = mapped_column(
        String(24), nullable=False, default=SourceStatus.PENDING.value
    )
    attempt: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    fetched_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    http_status: Mapped[int | None] = mapped_column(Integer, nullable=True)
    started_at: Mapped[datetime | None] = mapped_column(UTCDateTime(), nullable=True)
    finished_at: Mapped[datetime | None] = mapped_column(UTCDateTime(), nullable=True)
    error_category: Mapped[str | None] = mapped_column(String(24), nullable=True)
    error_message: Mapped[str | None] = mapped_column(Text, nullable=True)
    stats: Mapped[dict[str, Any]] = mapped_column(JSON, nullable=False, default=dict)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime(), nullable=False, default=utcnow)


class NewsItemRecord(Base):
    """Normalized news article persisted after collection."""

    __tablename__ = "news_items"
    __table_args__ = (
        UniqueConstraint("source_id", "external_id", name="uq_news_items_source_external"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    club_id: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    source_id: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    source_type: Mapped[str] = mapped_column(String(32), nullable=False)
    external_id: Mapped[str] = mapped_column(String(128), nullable=False)
    title: Mapped[str] = mapped_column(Text, nullable=False)
    url: Mapped[str] = mapped_column(Text, nullable=False)
    canonical_url: Mapped[str] = mapped_column(Text, nullable=False, index=True)
    published_at: Mapped[datetime | None] = mapped_column(UTCDateTime(), nullable=True)
    published_raw: Mapped[str | None] = mapped_column(Text, nullable=True)
    collected_at: Mapped[datetime] = mapped_column(UTCDateTime(), nullable=False)
    author: Mapped[str | None] = mapped_column(String(255), nullable=True)
    language: Mapped[str | None] = mapped_column(String(16), nullable=True)
    summary: Mapped[str | None] = mapped_column(Text, nullable=True)
    content: Mapped[str | None] = mapped_column(Text, nullable=True)
    image_url: Mapped[str | None] = mapped_column(Text, nullable=True)
    category: Mapped[str | None] = mapped_column(String(128), nullable=True)
    normalized_title: Mapped[str | None] = mapped_column(Text, nullable=True)
    normalized_body: Mapped[str | None] = mapped_column(Text, nullable=True)
    body_hash: Mapped[str | None] = mapped_column(String(64), nullable=True, index=True)
    url_normalization_version: Mapped[str | None] = mapped_column(String(16), nullable=True)
    time_normalization_version: Mapped[str | None] = mapped_column(String(16), nullable=True)
    text_normalization_version: Mapped[str | None] = mapped_column(String(16), nullable=True)
    data: Mapped[dict[str, Any]] = mapped_column(JSON, nullable=False, default=dict)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime(), nullable=False, default=utcnow)


class RetrievedArtifactRecord(Base):
    """Auditable evidence about one HTTP response; body stored as hash + preview."""

    __tablename__ = "retrieved_artifacts"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    source_id: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    url: Mapped[str] = mapped_column(Text, nullable=False)
    status_code: Mapped[int] = mapped_column(Integer, nullable=False)
    content_type: Mapped[str | None] = mapped_column(String(128), nullable=True)
    headers: Mapped[dict[str, str]] = mapped_column(JSON, nullable=False, default=dict)
    body_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    body_preview: Mapped[str | None] = mapped_column(Text, nullable=True)
    body_size: Mapped[int] = mapped_column(Integer, nullable=False)
    fetched_at: Mapped[datetime] = mapped_column(UTCDateTime(), nullable=False)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime(), nullable=False, default=utcnow)


class DedupCandidateRecord(Base):
    """Exact-duplicate candidate pair; marked, never merged at this stage."""

    __tablename__ = "dedup_candidates"
    __table_args__ = (
        UniqueConstraint(
            "left_news_item_id",
            "right_news_item_id",
            "reason",
            "rules_version",
            name="uq_dedup_candidates_pair",
        ),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    left_news_item_id: Mapped[str] = mapped_column(
        ForeignKey("news_items.id", ondelete="CASCADE"), nullable=False, index=True
    )
    right_news_item_id: Mapped[str] = mapped_column(
        ForeignKey("news_items.id", ondelete="CASCADE"), nullable=False, index=True
    )
    reason: Mapped[str] = mapped_column(String(32), nullable=False)
    rules_version: Mapped[str] = mapped_column(String(16), nullable=False)
    status: Mapped[str] = mapped_column(String(24), nullable=False, default="candidate")
    created_at: Mapped[datetime] = mapped_column(UTCDateTime(), nullable=False, default=utcnow)


class ProvenanceEdgeRecord(Base):
    """Publisher/origin/reporter relationship for one news item."""

    __tablename__ = "provenance_edges"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    news_item_id: Mapped[str] = mapped_column(
        ForeignKey("news_items.id", ondelete="CASCADE"), nullable=False, index=True
    )
    club_id: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    relation: Mapped[str] = mapped_column(String(16), nullable=False)
    reporter_id: Mapped[str | None] = mapped_column(String(64), nullable=True, index=True)
    reporter_name: Mapped[str | None] = mapped_column(String(255), nullable=True)
    organization_id: Mapped[str | None] = mapped_column(String(64), nullable=True)
    method: Mapped[str] = mapped_column(String(16), nullable=False)
    confidence: Mapped[float | None] = mapped_column(Float, nullable=True)
    evidence_snippet: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime(), nullable=False, default=utcnow)


class StoryRecord(Base):
    """A cluster of news items describing one real-world event."""

    __tablename__ = "stories"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    club_id: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    title: Mapped[str] = mapped_column(Text, nullable=False)
    status: Mapped[str] = mapped_column(String(24), nullable=False, default="new")
    first_seen_at: Mapped[datetime | None] = mapped_column(UTCDateTime(), nullable=True)
    last_seen_at: Mapped[datetime | None] = mapped_column(UTCDateTime(), nullable=True)
    last_reported_at: Mapped[datetime | None] = mapped_column(UTCDateTime(), nullable=True)
    delta_summary: Mapped[str | None] = mapped_column(Text, nullable=True)
    title_zh: Mapped[str | None] = mapped_column(Text, nullable=True)
    body_zh: Mapped[str | None] = mapped_column(Text, nullable=True)
    edit_status: Mapped[str] = mapped_column(String(16), nullable=False, default="raw")
    edited_at: Mapped[datetime | None] = mapped_column(UTCDateTime(), nullable=True)
    data: Mapped[dict[str, Any]] = mapped_column(JSON, nullable=False, default=dict)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime(), nullable=False, default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(
        UTCDateTime(), nullable=False, default=utcnow, onupdate=utcnow
    )


class StoryMemberRecord(Base):
    """One news item belonging to a story."""

    __tablename__ = "story_members"
    __table_args__ = (
        UniqueConstraint("story_id", "news_item_id", name="uq_story_members_story_item"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    story_id: Mapped[str] = mapped_column(
        ForeignKey("stories.id", ondelete="CASCADE"), nullable=False, index=True
    )
    news_item_id: Mapped[str] = mapped_column(
        ForeignKey("news_items.id", ondelete="CASCADE"), nullable=False, index=True
    )
    role: Mapped[str] = mapped_column(String(24), nullable=False, default="source")
    added_at: Mapped[datetime] = mapped_column(UTCDateTime(), nullable=False, default=utcnow)


class FactRecord(Base):
    """A statement extracted from a story with bound evidence."""

    __tablename__ = "facts"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    story_id: Mapped[str] = mapped_column(
        ForeignKey("stories.id", ondelete="CASCADE"), nullable=False, index=True
    )
    club_id: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    statement: Mapped[str] = mapped_column(Text, nullable=False)
    category: Mapped[str] = mapped_column(String(32), nullable=False, index=True)
    status: Mapped[str] = mapped_column(String(24), nullable=False, default="draft")
    source_type: Mapped[str] = mapped_column(String(24), nullable=False)
    contradiction_group_id: Mapped[str | None] = mapped_column(
        String(36), nullable=True, index=True
    )
    data: Mapped[dict[str, Any]] = mapped_column(JSON, nullable=False, default=dict)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime(), nullable=False, default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(
        UTCDateTime(), nullable=False, default=utcnow, onupdate=utcnow
    )


class FactEvidenceRecord(Base):
    """One news item supporting/contradicting a fact."""

    __tablename__ = "fact_evidence"
    __table_args__ = (
        UniqueConstraint("fact_id", "news_item_id", "role", name="uq_fact_evidence_item_role"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    fact_id: Mapped[str] = mapped_column(
        ForeignKey("facts.id", ondelete="CASCADE"), nullable=False, index=True
    )
    news_item_id: Mapped[str] = mapped_column(
        ForeignKey("news_items.id", ondelete="CASCADE"), nullable=False, index=True
    )
    role: Mapped[str] = mapped_column(String(16), nullable=False)
    url: Mapped[str] = mapped_column(Text, nullable=False)
    snippet: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime(), nullable=False, default=utcnow)


class StoryDecisionRecord(Base):
    """Audited scoring decision for one story."""

    __tablename__ = "story_decisions"
    __table_args__ = (
        UniqueConstraint("story_id", "rules_version", name="uq_story_decisions_story_rules"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    story_id: Mapped[str] = mapped_column(
        ForeignKey("stories.id", ondelete="CASCADE"), nullable=False, index=True
    )
    club_id: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    confidence: Mapped[float] = mapped_column(Float, nullable=False)
    importance: Mapped[float] = mapped_column(Float, nullable=False)
    publish_level: Mapped[str] = mapped_column(String(16), nullable=False)
    rules_version: Mapped[str] = mapped_column(String(16), nullable=False)
    qualifier: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    explanation: Mapped[dict[str, Any]] = mapped_column(JSON, nullable=False, default=dict)
    decided_at: Mapped[datetime] = mapped_column(UTCDateTime(), nullable=False, default=utcnow)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime(), nullable=False, default=utcnow)


class StoryClassificationRecord(Base):
    """Phase 13: Story 分类(类别/球队范围/人物/主题), 支持人工纠正。"""

    __tablename__ = "story_classifications"
    __table_args__ = (
        UniqueConstraint("story_id", "rules_version", name="uq_story_classifications_story_rules"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    story_id: Mapped[str] = mapped_column(
        ForeignKey("stories.id", ondelete="CASCADE"), nullable=False, index=True
    )
    club_id: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    category: Mapped[str] = mapped_column(String(32), nullable=False)
    team_scope: Mapped[str] = mapped_column(String(24), nullable=False)
    competition: Mapped[str | None] = mapped_column(String(64), nullable=True)
    people: Mapped[list[str]] = mapped_column(JSON, nullable=False, default=list)
    topics: Mapped[list[str]] = mapped_column(JSON, nullable=False, default=list)
    method: Mapped[str] = mapped_column(String(16), nullable=False, default="rule")
    rules_version: Mapped[str] = mapped_column(String(16), nullable=False)
    confidence: Mapped[float] = mapped_column(Float, nullable=False, default=1.0)
    evidence: Mapped[dict[str, Any]] = mapped_column(JSON, nullable=False, default=dict)
    operator: Mapped[str | None] = mapped_column(String(64), nullable=True)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime(), nullable=False, default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(
        UTCDateTime(), nullable=False, default=utcnow, onupdate=utcnow
    )


class EditorialContextRecord(Base):
    """Phase 13: 可叠加的 Editorial Context 及其证据与权重。"""

    __tablename__ = "editorial_contexts"
    __table_args__ = (
        UniqueConstraint(
            "club_id",
            "business_date",
            "context_id",
            "rules_version",
            name="uq_editorial_contexts_identity",
        ),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    club_id: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    business_date: Mapped[str] = mapped_column(String(10), nullable=False)
    context_id: Mapped[str] = mapped_column(String(32), nullable=False)
    label: Mapped[str] = mapped_column(String(64), nullable=False)
    weight: Mapped[float] = mapped_column(Float, nullable=False)
    evidence: Mapped[dict[str, Any]] = mapped_column(JSON, nullable=False, default=dict)
    rules_version: Mapped[str] = mapped_column(String(16), nullable=False)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime(), nullable=False, default=utcnow)


class RankDecisionRecord(Base):
    """Phase 13: 可解释的排序决策(层级/分项/强规则命中)。"""

    __tablename__ = "rank_decisions"
    __table_args__ = (
        UniqueConstraint(
            "story_id", "business_date", "rules_version", name="uq_rank_decisions_identity"
        ),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    club_id: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    business_date: Mapped[str] = mapped_column(String(10), nullable=False)
    story_id: Mapped[str] = mapped_column(
        ForeignKey("stories.id", ondelete="CASCADE"), nullable=False, index=True
    )
    module_id: Mapped[str] = mapped_column(String(64), nullable=False)
    tier: Mapped[str] = mapped_column(String(8), nullable=False)
    rank_position: Mapped[int | None] = mapped_column(Integer, nullable=True)
    content_priority: Mapped[float] = mapped_column(Float, nullable=False)
    breakdown: Mapped[dict[str, Any]] = mapped_column(JSON, nullable=False, default=dict)
    strong_rule_hits: Mapped[list[str]] = mapped_column(JSON, nullable=False, default=list)
    rules_version: Mapped[str] = mapped_column(String(16), nullable=False)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime(), nullable=False, default=utcnow)


class ReviewActionRecord(Base):
    """Phase 13: 人工编辑动作(置顶/降权/隐藏/改模块), 不无痕修改排序。"""

    __tablename__ = "review_actions"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    club_id: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    business_date: Mapped[str] = mapped_column(String(10), nullable=False)
    story_id: Mapped[str] = mapped_column(
        ForeignKey("stories.id", ondelete="CASCADE"), nullable=False, index=True
    )
    action: Mapped[str] = mapped_column(String(24), nullable=False)
    module_id: Mapped[str | None] = mapped_column(String(64), nullable=True)
    target_position: Mapped[int | None] = mapped_column(Integer, nullable=True)
    reason: Mapped[str | None] = mapped_column(Text, nullable=True)
    operator: Mapped[str | None] = mapped_column(String(64), nullable=True)
    expires_at: Mapped[datetime | None] = mapped_column(UTCDateTime(), nullable=True)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime(), nullable=False, default=utcnow)


class TransferCaseRecord(Base):
    """Phase 14: 转会事件(球员/方向/阶段/时间线), 官宣前消息演进的聚合单元。"""

    __tablename__ = "transfer_cases"
    __table_args__ = (
        UniqueConstraint(
            "club_id",
            "player_name",
            "direction",
            name="uq_transfer_cases_identity",
        ),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    club_id: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    player_name: Mapped[str] = mapped_column(String(128), nullable=False)
    direction: Mapped[str] = mapped_column(String(8), nullable=False)
    from_club: Mapped[str | None] = mapped_column(String(128), nullable=True)
    to_club: Mapped[str | None] = mapped_column(String(128), nullable=True)
    current_stage: Mapped[str] = mapped_column(String(24), nullable=False, default="rumor")
    status: Mapped[str] = mapped_column(String(16), nullable=False, default="active")
    story_ids: Mapped[list[str]] = mapped_column(JSON, nullable=False, default=list)
    first_seen_at: Mapped[datetime] = mapped_column(UTCDateTime(), nullable=False, default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(
        UTCDateTime(), nullable=False, default=utcnow, onupdate=utcnow
    )
    created_at: Mapped[datetime] = mapped_column(UTCDateTime(), nullable=False, default=utcnow)


class TransferClaimRecord(Base):
    """Phase 14: 一个具体转会声称, 转载合并到 origin, 支持条件与时间范围。"""

    __tablename__ = "transfer_claims"
    __table_args__ = (
        UniqueConstraint(
            "case_id",
            "story_id",
            "claim_type",
            "raw_hash",
            name="uq_transfer_claims_identity",
        ),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    case_id: Mapped[str] = mapped_column(
        ForeignKey("transfer_cases.id", ondelete="CASCADE"), nullable=False, index=True
    )
    club_id: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    story_id: Mapped[str | None] = mapped_column(
        ForeignKey("stories.id", ondelete="SET NULL"), nullable=True, index=True
    )
    claim_type: Mapped[str] = mapped_column(String(24), nullable=False)
    player_name: Mapped[str] = mapped_column(String(128), nullable=False)
    direction: Mapped[str] = mapped_column(String(8), nullable=False)
    from_club: Mapped[str | None] = mapped_column(String(128), nullable=True)
    to_club: Mapped[str | None] = mapped_column(String(128), nullable=True)
    amount_eur: Mapped[float | None] = mapped_column(Float, nullable=True)
    conditions: Mapped[dict[str, Any]] = mapped_column(JSON, nullable=False, default=dict)
    valid_from: Mapped[datetime | None] = mapped_column(UTCDateTime(), nullable=True)
    valid_to: Mapped[datetime | None] = mapped_column(UTCDateTime(), nullable=True)
    raw_text: Mapped[str] = mapped_column(Text, nullable=False)
    raw_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    publisher: Mapped[str | None] = mapped_column(String(128), nullable=True)
    origin_claim_id: Mapped[str | None] = mapped_column(
        ForeignKey("transfer_claims.id", ondelete="SET NULL"), nullable=True
    )
    is_duplicate: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    parse_confidence: Mapped[float] = mapped_column(Float, nullable=False, default=1.0)
    extracted_at: Mapped[datetime] = mapped_column(UTCDateTime(), nullable=False, default=utcnow)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime(), nullable=False, default=utcnow)


class TransferClaimEvidenceRecord(Base):
    """Phase 14: Claim 证据(原文/链接/引用), 可追溯。"""

    __tablename__ = "transfer_claim_evidence"
    __table_args__ = (
        UniqueConstraint(
            "claim_id",
            "news_item_id",
            "evidence_type",
            name="uq_transfer_claim_evidence_triple",
        ),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    claim_id: Mapped[str] = mapped_column(
        ForeignKey("transfer_claims.id", ondelete="CASCADE"), nullable=False, index=True
    )
    news_item_id: Mapped[str] = mapped_column(
        ForeignKey("news_items.id", ondelete="CASCADE"), nullable=False, index=True
    )
    evidence_type: Mapped[str] = mapped_column(String(24), nullable=False)
    value: Mapped[str] = mapped_column(Text, nullable=False)
    url: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime(), nullable=False, default=utcnow)


class TransferClaimOutcomeRecord(Base):
    """Phase 14: Claim 结果核验, aborted_external 不处罚来源。"""

    __tablename__ = "transfer_claim_outcomes"
    __table_args__ = (
        UniqueConstraint(
            "claim_id",
            "source_type",
            name="uq_transfer_outcomes_claim_source",
        ),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    claim_id: Mapped[str] = mapped_column(
        ForeignKey("transfer_claims.id", ondelete="CASCADE"), nullable=False, index=True
    )
    case_id: Mapped[str] = mapped_column(
        ForeignKey("transfer_cases.id", ondelete="CASCADE"), nullable=False, index=True
    )
    outcome_type: Mapped[str] = mapped_column(String(32), nullable=False)
    evidence: Mapped[dict[str, Any]] = mapped_column(JSON, nullable=False, default=dict)
    operator: Mapped[str | None] = mapped_column(String(64), nullable=True)
    source_type: Mapped[str] = mapped_column(String(16), nullable=False, default="manual")
    created_at: Mapped[datetime] = mapped_column(UTCDateTime(), nullable=False, default=utcnow)


class TransferProbabilitySnapshotRecord(Base):
    """Phase 14: 可回放的概率快照(追加写), 保存特征、模型版本与证据截止。"""

    __tablename__ = "transfer_probability_snapshots"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    case_id: Mapped[str] = mapped_column(
        ForeignKey("transfer_cases.id", ondelete="CASCADE"), nullable=False, index=True
    )
    club_id: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    probability: Mapped[float] = mapped_column(Float, nullable=False)
    interval_low: Mapped[float] = mapped_column(Float, nullable=False)
    interval_high: Mapped[float] = mapped_column(Float, nullable=False)
    level: Mapped[str] = mapped_column(String(16), nullable=False)
    feature_breakdown: Mapped[dict[str, Any]] = mapped_column(JSON, nullable=False, default=dict)
    model_version: Mapped[str] = mapped_column(String(16), nullable=False)
    evidence_cutoff: Mapped[datetime] = mapped_column(UTCDateTime(), nullable=False, default=utcnow)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime(), nullable=False, default=utcnow)


class SourceCandidateRecord(Base):
    """Phase 15: 自动发现的信源候选; 未 approved 前绝不进入生产采集。"""

    __tablename__ = "source_candidates"
    __table_args__ = (
        UniqueConstraint("club_id", "kind", "name", name="uq_source_candidates_identity"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    club_id: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    kind: Mapped[str] = mapped_column(String(16), nullable=False)
    name: Mapped[str] = mapped_column(String(255), nullable=False)
    homepage_url: Mapped[str | None] = mapped_column(Text, nullable=True)
    source_type: Mapped[str | None] = mapped_column(String(24), nullable=True)
    status: Mapped[str] = mapped_column(String(24), nullable=False, default="discovered")
    discovery_method: Mapped[str] = mapped_column(String(24), nullable=False)
    first_seen_at: Mapped[datetime] = mapped_column(UTCDateTime(), nullable=False, default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(
        UTCDateTime(), nullable=False, default=utcnow, onupdate=utcnow
    )
    created_at: Mapped[datetime] = mapped_column(UTCDateTime(), nullable=False, default=utcnow)


class SourceCandidateEvidenceRecord(Base):
    """Phase 15: 候选证据(链接/提及/Dossier), 支撑人工审批。"""

    __tablename__ = "source_candidate_evidence"
    __table_args__ = (
        UniqueConstraint(
            "candidate_id",
            "evidence_type",
            "value",
            name="uq_source_candidate_evidence_triple",
        ),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    candidate_id: Mapped[str] = mapped_column(
        ForeignKey("source_candidates.id", ondelete="CASCADE"), nullable=False, index=True
    )
    evidence_type: Mapped[str] = mapped_column(String(24), nullable=False)
    value: Mapped[str] = mapped_column(Text, nullable=False)
    url: Mapped[str | None] = mapped_column(Text, nullable=True)
    operator: Mapped[str | None] = mapped_column(String(64), nullable=True)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime(), nullable=False, default=utcnow)


class SourceHealthSnapshotRecord(Base):
    """Phase 15: 抓取健康度快照(成功率/延迟/连续失败/新鲜度), 与内容可靠度分离。"""

    __tablename__ = "source_health_snapshots"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    club_id: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    source_id: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    window_start: Mapped[datetime] = mapped_column(UTCDateTime(), nullable=False)
    window_end: Mapped[datetime] = mapped_column(UTCDateTime(), nullable=False)
    success_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    fail_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    avg_latency_ms: Mapped[float | None] = mapped_column(Float, nullable=True)
    parse_success_rate: Mapped[float | None] = mapped_column(Float, nullable=True)
    consecutive_failures: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    freshness_hours: Mapped[float | None] = mapped_column(Float, nullable=True)
    status: Mapped[str] = mapped_column(String(16), nullable=False, default="healthy")
    created_at: Mapped[datetime] = mapped_column(UTCDateTime(), nullable=False, default=utcnow)


class ReliabilitySnapshotRecord(Base):
    """Phase 15: 可追溯的可靠度快照(先验/样本/估计/区间/漂移)。"""

    __tablename__ = "reliability_snapshots"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    club_id: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    subject_type: Mapped[str] = mapped_column(String(16), nullable=False)
    subject_id: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    topic: Mapped[str] = mapped_column(String(32), nullable=False)
    claim_type: Mapped[str] = mapped_column(String(24), nullable=False)
    window_start: Mapped[datetime] = mapped_column(UTCDateTime(), nullable=False)
    window_end: Mapped[datetime] = mapped_column(UTCDateTime(), nullable=False)
    prior_alpha: Mapped[float] = mapped_column(Float, nullable=False)
    prior_beta: Mapped[float] = mapped_column(Float, nullable=False)
    sample_size: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    effective_samples: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    estimate: Mapped[float | None] = mapped_column(Float, nullable=True)
    interval_low: Mapped[float | None] = mapped_column(Float, nullable=True)
    interval_high: Mapped[float | None] = mapped_column(Float, nullable=True)
    drift: Mapped[float | None] = mapped_column(Float, nullable=True)
    level: Mapped[str] = mapped_column(String(16), nullable=False, default="insufficient")
    model_version: Mapped[str] = mapped_column(String(16), nullable=False)
    evidence_refs: Mapped[list[str]] = mapped_column(JSON, nullable=False, default=list)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime(), nullable=False, default=utcnow)


class FixtureRecord(Base):
    """Phase 16: 结构化赛程; 同一身份(对阵+开球时间)修订只更新不重复。"""

    __tablename__ = "fixtures"
    __table_args__ = (
        UniqueConstraint(
            "club_id",
            "competition",
            "home_club",
            "away_club",
            "kickoff_at",
            name="uq_fixtures_identity",
        ),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    club_id: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    competition: Mapped[str] = mapped_column(String(64), nullable=False)
    round_label: Mapped[str | None] = mapped_column(String(64), nullable=True)
    home_club: Mapped[str] = mapped_column(String(128), nullable=False)
    away_club: Mapped[str] = mapped_column(String(128), nullable=False)
    kickoff_at: Mapped[datetime] = mapped_column(UTCDateTime(), nullable=False, index=True)
    status: Mapped[str] = mapped_column(String(16), nullable=False, default="scheduled")
    home_score: Mapped[int | None] = mapped_column(Integer, nullable=True)
    away_score: Mapped[int | None] = mapped_column(Integer, nullable=True)
    external_id: Mapped[str | None] = mapped_column(String(128), nullable=True)
    source_url: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime(), nullable=False, default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(
        UTCDateTime(), nullable=False, default=utcnow, onupdate=utcnow
    )


class LineupRecord(Base):
    """Phase 16: 一场比赛的一队球员(首发/替补/位置/号码)。"""

    __tablename__ = "lineups"
    __table_args__ = (
        UniqueConstraint("fixture_id", "club", "player_name", name="uq_lineups_identity"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    fixture_id: Mapped[str] = mapped_column(
        ForeignKey("fixtures.id", ondelete="CASCADE"), nullable=False, index=True
    )
    club: Mapped[str] = mapped_column(String(16), nullable=False)
    player_name: Mapped[str] = mapped_column(String(128), nullable=False)
    position: Mapped[str | None] = mapped_column(String(32), nullable=True)
    shirt_number: Mapped[int | None] = mapped_column(Integer, nullable=True)
    is_starting: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    source_url: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime(), nullable=False, default=utcnow)


class PlayerAppearanceRecord(Base):
    """Phase 16: 球员单场出场与统计(口径由 Provider 记录引用)。"""

    __tablename__ = "player_appearances"
    __table_args__ = (
        UniqueConstraint(
            "fixture_id", "club", "player_name", name="uq_player_appearances_identity"
        ),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    fixture_id: Mapped[str] = mapped_column(
        ForeignKey("fixtures.id", ondelete="CASCADE"), nullable=False, index=True
    )
    club: Mapped[str] = mapped_column(String(16), nullable=False)
    player_name: Mapped[str] = mapped_column(String(128), nullable=False)
    minutes: Mapped[int | None] = mapped_column(Integer, nullable=True)
    goals: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    assists: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    events: Mapped[list[dict[str, Any]]] = mapped_column(JSON, nullable=False, default=list)
    source_url: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime(), nullable=False, default=utcnow)


class SquadMembershipRecord(Base):
    """Phase 16: 球员-俱乐部归属与球队范围(带有效期, 支撑国脚模块过滤)。"""

    __tablename__ = "squad_memberships"
    __table_args__ = (
        UniqueConstraint(
            "club_id", "player_name", "valid_from", name="uq_squad_memberships_identity"
        ),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    club_id: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    player_name: Mapped[str] = mapped_column(String(128), nullable=False)
    team_scope: Mapped[str] = mapped_column(String(24), nullable=False, default="first_team")
    valid_from: Mapped[datetime] = mapped_column(UTCDateTime(), nullable=False)
    valid_to: Mapped[datetime | None] = mapped_column(UTCDateTime(), nullable=True)
    external_id: Mapped[str | None] = mapped_column(String(128), nullable=True)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime(), nullable=False, default=utcnow)


class NationalTeamCallupRecord(Base):
    """Phase 16: 国脚征召/退队/回归/伤病(带有效期与来源)。"""

    __tablename__ = "national_team_callups"
    __table_args__ = (
        UniqueConstraint(
            "club_id",
            "player_name",
            "national_team",
            "valid_from",
            name="uq_national_team_callups_identity",
        ),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    club_id: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    player_name: Mapped[str] = mapped_column(String(128), nullable=False)
    national_team: Mapped[str] = mapped_column(String(128), nullable=False)
    competition: Mapped[str | None] = mapped_column(String(64), nullable=True)
    status: Mapped[str] = mapped_column(String(16), nullable=False, default="called_up")
    valid_from: Mapped[datetime] = mapped_column(UTCDateTime(), nullable=False)
    valid_to: Mapped[datetime | None] = mapped_column(UTCDateTime(), nullable=True)
    source_url: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime(), nullable=False, default=utcnow)


class ExperimentRunRecord(Base):
    """A/B 权重实验: 同一输入快照跑 base/variant 两份 Edition, 人工裁决后写回。"""

    __tablename__ = "experiment_runs"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    club_id: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    business_date: Mapped[str] = mapped_column(String(10), nullable=False)
    input_snapshot_id: Mapped[str] = mapped_column(String(36), nullable=False)
    base_edition_id: Mapped[str] = mapped_column(String(36), nullable=False)
    variant_edition_id: Mapped[str] = mapped_column(String(36), nullable=False)
    base_rules_version: Mapped[str] = mapped_column(String(16), nullable=False)
    variant_rules_version: Mapped[str] = mapped_column(String(16), nullable=False)
    override_spec: Mapped[dict[str, str]] = mapped_column(JSON, nullable=False, default=dict)
    base_weights: Mapped[dict[str, float]] = mapped_column(JSON, nullable=False, default=dict)
    variant_weights: Mapped[dict[str, float]] = mapped_column(JSON, nullable=False, default=dict)
    status: Mapped[str] = mapped_column(String(16), nullable=False, default="running")
    winner: Mapped[str | None] = mapped_column(String(8), nullable=True)
    decided_by: Mapped[str | None] = mapped_column(String(64), nullable=True)
    reason: Mapped[str | None] = mapped_column(Text, nullable=True)
    decided_at: Mapped[datetime | None] = mapped_column(UTCDateTime(), nullable=True)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime(), nullable=False, default=utcnow)


class OperationRequestRecord(Base):
    """持久化的 Web/API 操作请求, 由单 Worker 执行。"""

    __tablename__ = "operation_requests"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    operation_id: Mapped[str] = mapped_column(String(96), nullable=False, index=True)
    club_id: Mapped[str | None] = mapped_column(String(64), nullable=True, index=True)
    business_date: Mapped[str | None] = mapped_column(String(10), nullable=True, index=True)
    parameters: Mapped[dict[str, Any]] = mapped_column(JSON, nullable=False, default=dict)
    actor: Mapped[str] = mapped_column(String(64), nullable=False, default="local-admin")
    reason: Mapped[str | None] = mapped_column(Text, nullable=True)
    idempotency_key: Mapped[str | None] = mapped_column(String(128), nullable=True, unique=True)
    config_hash: Mapped[str | None] = mapped_column(String(64), nullable=True)
    status: Mapped[str] = mapped_column(String(24), nullable=False, default="queued", index=True)
    result: Mapped[dict[str, Any]] = mapped_column(JSON, nullable=False, default=dict)
    error_message: Mapped[str | None] = mapped_column(Text, nullable=True)
    requested_at: Mapped[datetime] = mapped_column(UTCDateTime(), nullable=False, default=utcnow)
    started_at: Mapped[datetime | None] = mapped_column(UTCDateTime(), nullable=True)
    finished_at: Mapped[datetime | None] = mapped_column(UTCDateTime(), nullable=True)


class OperationEventRecord(Base):
    """Operation 的追加写事件, 供运行回放和 SSE 使用。"""

    __tablename__ = "operation_events"
    __table_args__ = (
        UniqueConstraint("operation_request_id", "sequence", name="uq_operation_event_seq"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    operation_request_id: Mapped[str] = mapped_column(
        ForeignKey("operation_requests.id", ondelete="CASCADE"), nullable=False, index=True
    )
    sequence: Mapped[int] = mapped_column(Integer, nullable=False)
    event_type: Mapped[str] = mapped_column(String(32), nullable=False)
    stage_id: Mapped[str | None] = mapped_column(String(64), nullable=True)
    message: Mapped[str | None] = mapped_column(Text, nullable=True)
    payload: Mapped[dict[str, Any]] = mapped_column(JSON, nullable=False, default=dict)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime(), nullable=False, default=utcnow)


class AuditEventRecord(Base):
    """高风险与人工操作的统一审计事件。"""

    __tablename__ = "audit_events"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    actor: Mapped[str] = mapped_column(String(64), nullable=False)
    action: Mapped[str] = mapped_column(String(96), nullable=False, index=True)
    target_type: Mapped[str] = mapped_column(String(48), nullable=False)
    target_id: Mapped[str | None] = mapped_column(String(128), nullable=True)
    operation_request_id: Mapped[str | None] = mapped_column(
        ForeignKey("operation_requests.id", ondelete="SET NULL"), nullable=True, index=True
    )
    reason: Mapped[str | None] = mapped_column(Text, nullable=True)
    before: Mapped[dict[str, Any]] = mapped_column(JSON, nullable=False, default=dict)
    after: Mapped[dict[str, Any]] = mapped_column(JSON, nullable=False, default=dict)
    config_hash: Mapped[str | None] = mapped_column(String(64), nullable=True)
    result: Mapped[str] = mapped_column(String(24), nullable=False, default="success")
    created_at: Mapped[datetime] = mapped_column(UTCDateTime(), nullable=False, default=utcnow)


class DailyReportRecord(Base):
    """One generated daily report."""

    __tablename__ = "daily_reports"
    __table_args__ = (
        UniqueConstraint("club_id", "report_date", name="uq_daily_reports_club_date"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    club_id: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    report_date: Mapped[str] = mapped_column(String(10), nullable=False)
    status: Mapped[str] = mapped_column(String(16), nullable=False, default="draft")
    data: Mapped[dict[str, Any]] = mapped_column(JSON, nullable=False, default=dict)
    render_paths: Mapped[dict[str, str]] = mapped_column(JSON, nullable=False, default=dict)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime(), nullable=False, default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(
        UTCDateTime(), nullable=False, default=utcnow, onupdate=utcnow
    )


class JobLockRecord(Base):
    """One active pipeline lock."""

    __tablename__ = "job_locks"
    __table_args__ = (UniqueConstraint("lock_key", name="uq_job_locks_key"),)

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    lock_key: Mapped[str] = mapped_column(String(128), nullable=False)
    run_id: Mapped[str | None] = mapped_column(String(36), nullable=True)
    locked_at: Mapped[datetime] = mapped_column(UTCDateTime(), nullable=False)
    heartbeat_at: Mapped[datetime] = mapped_column(UTCDateTime(), nullable=False)
    expires_at: Mapped[datetime] = mapped_column(UTCDateTime(), nullable=False)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime(), nullable=False, default=utcnow)


class QualityEvaluationRecord(Base):
    """One daily human evaluation used for shadow-run acceptance."""

    __tablename__ = "quality_evaluations"
    __table_args__ = (UniqueConstraint("club_id", "report_date", name="uq_quality_eval_club_date"),)

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    club_id: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    report_date: Mapped[str] = mapped_column(String(10), nullable=False)
    gold_count: Mapped[int] = mapped_column(Integer, nullable=False)
    captured_count: Mapped[int] = mapped_column(Integer, nullable=False)
    overlaps: Mapped[int] = mapped_column(Integer, nullable=False)
    duplicate_story_count: Mapped[int] = mapped_column(Integer, nullable=False)
    fact_errors: Mapped[int] = mapped_column(Integer, nullable=False)
    serious_errors: Mapped[int] = mapped_column(Integer, nullable=False)
    recall: Mapped[float] = mapped_column(Float, nullable=False)
    precision: Mapped[float] = mapped_column(Float, nullable=False)
    duplicate_rate: Mapped[float] = mapped_column(Float, nullable=False)
    fact_error_rate: Mapped[float] = mapped_column(Float, nullable=False)
    note: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime(), nullable=False, default=utcnow)


class StageArtifactRecord(Base):
    """Phase 11: 版本化阶段产物, 记录内容 hash 与范围。"""

    __tablename__ = "stage_artifacts"
    __table_args__ = (
        UniqueConstraint(
            "artifact_type",
            "scope_key",
            "contract_version",
            "content_hash",
            name="uq_stage_artifacts_type_scope_hash",
        ),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    job_run_id: Mapped[str | None] = mapped_column(String(36), nullable=True)
    stage_run_id: Mapped[str | None] = mapped_column(String(36), nullable=True)
    artifact_type: Mapped[str] = mapped_column(String(32), nullable=False, index=True)
    contract_version: Mapped[str] = mapped_column(String(16), nullable=False)
    scope_key: Mapped[str] = mapped_column(String(255), nullable=False, index=True)
    content_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    storage_ref: Mapped[str | None] = mapped_column(Text, nullable=True)
    config_hash: Mapped[str | None] = mapped_column(String(64), nullable=True)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime(), nullable=False, default=utcnow)


class StageArtifactInputRecord(Base):
    """Phase 11: Artifact DAG 边。"""

    __tablename__ = "stage_artifact_inputs"
    __table_args__ = (
        UniqueConstraint(
            "output_artifact_id",
            "input_artifact_id",
            "role",
            name="uq_stage_artifact_inputs_triple",
        ),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    output_artifact_id: Mapped[str] = mapped_column(
        ForeignKey("stage_artifacts.id", ondelete="CASCADE"), nullable=False, index=True
    )
    input_artifact_id: Mapped[str] = mapped_column(
        ForeignKey("stage_artifacts.id", ondelete="CASCADE"), nullable=False
    )
    role: Mapped[str] = mapped_column(String(32), nullable=False)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime(), nullable=False, default=utcnow)


class InputSnapshotRecord(Base):
    """Phase 11: 固定输入快照, 冻结一次 compose 所依赖的 Story/Fact 范围。"""

    __tablename__ = "input_snapshots"
    __table_args__ = (
        UniqueConstraint("scope_key", "content_hash", name="uq_input_snapshots_scope_hash"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    club_id: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    business_date: Mapped[str] = mapped_column(String(10), nullable=False)
    snapshot_type: Mapped[str] = mapped_column(String(24), nullable=False, default="story_set")
    scope_key: Mapped[str] = mapped_column(String(255), nullable=False, index=True)
    as_of: Mapped[datetime | None] = mapped_column(UTCDateTime(), nullable=True)
    source_run_id: Mapped[str | None] = mapped_column(String(36), nullable=True)
    content_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    payload: Mapped[dict[str, Any]] = mapped_column(JSON, nullable=False)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime(), nullable=False, default=utcnow)


class EditionRunRecord(Base):
    """Phase 11: 同一事实快照下的一份编辑版本。"""

    __tablename__ = "edition_runs"
    __table_args__ = (
        UniqueConstraint(
            "club_id",
            "business_date",
            "profile_id",
            "profile_version",
            "input_snapshot_id",
            name="uq_edition_runs_identity",
        ),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    club_id: Mapped[str] = mapped_column(String(64), nullable=False)
    business_date: Mapped[str] = mapped_column(String(10), nullable=False)
    profile_id: Mapped[str] = mapped_column(String(64), nullable=False)
    profile_version: Mapped[str] = mapped_column(String(16), nullable=False)
    input_snapshot_id: Mapped[str] = mapped_column(String(36), nullable=False)
    context_snapshot_id: Mapped[str | None] = mapped_column(String(36), nullable=True)
    status: Mapped[str] = mapped_column(String(16), nullable=False, default="draft")
    schema_version: Mapped[str] = mapped_column(String(16), nullable=False)
    config_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime(), nullable=False, default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(
        UTCDateTime(), nullable=False, default=utcnow, onupdate=utcnow
    )


class EditionModuleRecord(Base):
    """Phase 11: Edition 内一个内容模块。"""

    __tablename__ = "edition_modules"
    __table_args__ = (
        UniqueConstraint("edition_id", "position", name="uq_edition_modules_position"),
        UniqueConstraint("edition_id", "module_id", name="uq_edition_modules_id"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    edition_id: Mapped[str] = mapped_column(
        ForeignKey("edition_runs.id", ondelete="CASCADE"), nullable=False, index=True
    )
    module_id: Mapped[str] = mapped_column(String(64), nullable=False)
    module_type: Mapped[str] = mapped_column(String(32), nullable=False)
    title: Mapped[str] = mapped_column(String(255), nullable=False)
    position: Mapped[int] = mapped_column(Integer, nullable=False)
    priority_tier: Mapped[str] = mapped_column(String(16), nullable=False)
    render_hints: Mapped[dict[str, Any]] = mapped_column(JSON, nullable=False, default=dict)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime(), nullable=False, default=utcnow)


class EditionItemRecord(Base):
    """Phase 11: Edition 内一个 Story 条目。"""

    __tablename__ = "edition_items"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    edition_module_id: Mapped[str] = mapped_column(
        ForeignKey("edition_modules.id", ondelete="CASCADE"), nullable=False, index=True
    )
    story_id: Mapped[str | None] = mapped_column(String(36), nullable=True)
    position: Mapped[int] = mapped_column(Integer, nullable=False)
    title: Mapped[str] = mapped_column(Text, nullable=False)
    body: Mapped[str | None] = mapped_column(Text, nullable=True)
    confidence: Mapped[float] = mapped_column(Float, nullable=False)
    content_priority: Mapped[float] = mapped_column(Float, nullable=False)
    certainty_label: Mapped[str] = mapped_column(String(32), nullable=False)
    fact_refs: Mapped[list[str]] = mapped_column(JSON, nullable=False, default=list)
    source_refs: Mapped[list[dict[str, str]]] = mapped_column(JSON, nullable=False, default=list)
    content_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime(), nullable=False, default=utcnow)


class RenderArtifactRecord(Base):
    """Phase 11: 同一 Edition 的一份确定性渲染结果。"""

    __tablename__ = "render_artifacts"
    __table_args__ = (
        UniqueConstraint(
            "edition_id",
            "format",
            "template_id",
            "template_version",
            "renderer_version",
            name="uq_render_artifacts_identity",
        ),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    edition_id: Mapped[str] = mapped_column(
        ForeignKey("edition_runs.id", ondelete="CASCADE"), nullable=False, index=True
    )
    format: Mapped[str] = mapped_column(String(16), nullable=False)
    template_id: Mapped[str] = mapped_column(String(64), nullable=False)
    template_version: Mapped[str] = mapped_column(String(16), nullable=False)
    renderer_version: Mapped[str] = mapped_column(String(16), nullable=False)
    path: Mapped[str] = mapped_column(Text, nullable=False)
    content_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    status: Mapped[str] = mapped_column(String(16), nullable=False, default="done")
    error: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime(), nullable=False, default=utcnow)


class PublicationRecord(Base):
    """Phase 17 slice: 一次多渠道发布/草稿推送的审计记录。"""

    __tablename__ = "publication_records"
    __table_args__ = (
        UniqueConstraint("edition_id", "channel_id", name="uq_publication_records_edition_channel"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    club_id: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    business_date: Mapped[str] = mapped_column(String(10), nullable=False)
    edition_id: Mapped[str] = mapped_column(String(36), nullable=False, index=True)
    channel_id: Mapped[str] = mapped_column(String(32), nullable=False, default="wechat")
    render_artifact_id: Mapped[str | None] = mapped_column(String(36), nullable=True)
    status: Mapped[str] = mapped_column(String(16), nullable=False, default="draft")
    external_id: Mapped[str | None] = mapped_column(String(128), nullable=True)
    external_url: Mapped[str | None] = mapped_column(String(255), nullable=True)
    attempt_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    last_error: Mapped[str | None] = mapped_column(Text, nullable=True)
    payload: Mapped[dict[str, Any]] = mapped_column(JSON, nullable=False, default=dict)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime(), nullable=False, default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(
        UTCDateTime(), nullable=False, default=utcnow, onupdate=utcnow
    )
