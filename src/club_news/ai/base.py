"""AI provider protocol and fact candidate model."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Protocol

from club_news.storage.models import NewsItemRecord, StoryRecord


@dataclass(frozen=True)
class FactCandidate:
    statement: str
    category: str
    news_item_id: str
    role: str = "support"
    source_type: str = "reported"
    contradicts: bool = False


class AIProvider(Protocol):
    """Semantic fact extraction; implementers must never invent sources."""

    def extract_fact_candidates(
        self,
        story: StoryRecord,
        members: list[NewsItemRecord],
    ) -> list[FactCandidate]: ...
