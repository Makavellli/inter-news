"""Persistence and repository boundary."""

from club_news.storage.db import create_engine, create_session_factory, database_url_from_config
from club_news.storage.models import (
    Base,
    DedupCandidateRecord,
    ErrorCategory,
    JobRun,
    JobStatus,
    NewsItemRecord,
    RetrievedArtifactRecord,
    SourceRun,
    SourceStatus,
    StageRun,
    StageStatus,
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
    "RetrievedArtifactRecord",
    "RetrievedArtifactRepository",
    "SourceRun",
    "SourceRunRepository",
    "SourceStatus",
    "StageRun",
    "StageRunRepository",
    "StageStatus",
    "create_engine",
    "create_session_factory",
    "database_url_from_config",
    "utcnow",
]
