"""Persistence and repository boundary."""

from club_news.storage.db import create_engine, create_session_factory, database_url_from_config
from club_news.storage.models import (
    Base,
    DedupCandidateRecord,
    ErrorCategory,
    JobRun,
    JobStatus,
    NewsItemRecord,
    ProvenanceEdgeRecord,
    RetrievedArtifactRecord,
    SourceRun,
    SourceStatus,
    StageRun,
    StageStatus,
    StoryMemberRecord,
    StoryRecord,
    utcnow,
)
from club_news.storage.repository import (
    JobRunRepository,
    NewsItemRepository,
    RetrievedArtifactRepository,
    SourceRunRepository,
    StageRunRepository,
)

__all__ = [
    "Base",
    "DedupCandidateRecord",
    "ErrorCategory",
    "JobRun",
    "JobRunRepository",
    "JobStatus",
    "NewsItemRecord",
    "NewsItemRepository",
    "ProvenanceEdgeRecord",
    "RetrievedArtifactRecord",
    "RetrievedArtifactRepository",
    "SourceRun",
    "SourceRunRepository",
    "SourceStatus",
    "StageRun",
    "StageRunRepository",
    "StageStatus",
    "StoryMemberRecord",
    "StoryRecord",
    "create_engine",
    "create_session_factory",
    "database_url_from_config",
    "utcnow",
]
