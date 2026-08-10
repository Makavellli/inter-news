"""Concrete AI providers; only the mock is used offline."""

from __future__ import annotations

import re

from club_news.ai.base import FactCandidate
from club_news.storage.models import NewsItemRecord, StoryRecord


class MockProvider:
    """Deterministic provider used for tests and dry runs."""

    def extract_fact_candidates(
        self,
        story: StoryRecord,
        members: list[NewsItemRecord],
    ) -> list[FactCandidate]:
        candidates: list[FactCandidate] = []
        for member in members:
            text = (member.content or "") + " " + (member.summary or "")
            if re.search(r"\bofficial\b|\bufficiale\b", text, re.IGNORECASE):
                candidates.append(
                    FactCandidate(
                        statement=f"{story.title}: official confirmation",
                        category="official",
                        news_item_id=member.id,
                        source_type="official",
                    )
                )
            fee = re.search(r"€\s?(\d+(?:\.\d+)?)\s?m", text, re.IGNORECASE)
            if fee:
                candidates.append(
                    FactCandidate(
                        statement=f"Transfer fee around EUR {fee.group(1)} million",
                        category="transfer_fee",
                        news_item_id=member.id,
                    )
                )
        return candidates


class CodexProvider:
    """Adapter for the Codex CLI; requires codex on PATH and network access."""

    def __init__(self, command: str = "codex", model: str | None = None) -> None:
        self._command = command
        self._model = model

    def extract_fact_candidates(
        self,
        story: StoryRecord,
        members: list[NewsItemRecord],
    ) -> list[FactCandidate]:
        raise RuntimeError("CodexProvider is not enabled for offline runs; use MockProvider in CI")
