# 中文业务说明: 信源适配器注册表。

"""Source adapter registry."""

from __future__ import annotations

from collections.abc import Sequence

from club_news.config.models import SourceConfig
from club_news.sources.base import SourceAdapter, SourceError


class SourceAdapterNotFound(SourceError):
    def __init__(self, source_id: str, source_type: str) -> None:
        super().__init__(f"no adapter for source {source_id!r} (type {source_type})", kind="config")


class SourceRegistry:
    def __init__(self, adapters: Sequence[SourceAdapter]) -> None:
        self._adapters = list(adapters)

    def resolve(self, source: SourceConfig) -> SourceAdapter:
        for adapter in self._adapters:
            if adapter.supports(source):
                return adapter
        raise SourceAdapterNotFound(source.id, source.type)

    def adapters(self) -> list[SourceAdapter]:
        return list(self._adapters)
