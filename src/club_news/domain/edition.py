"""EditionSpec 领域对象: 内容与渠道之间的稳定编辑契约。"""

from __future__ import annotations

from pydantic import BaseModel, ConfigDict, Field


class EditionItemSpec(BaseModel):
    model_config = ConfigDict(extra="forbid")

    story_id: str | None = None
    position: int = 0
    title: str
    body: str | None = None
    confidence: float
    content_priority: float
    certainty_label: str
    fact_refs: list[str] = Field(default_factory=list)
    source_refs: list[dict[str, str]] = Field(default_factory=list)
    content_hash: str


class EditionModuleSpec(BaseModel):
    model_config = ConfigDict(extra="forbid")

    module_id: str
    module_type: str
    title: str
    position: int
    priority_tier: str
    render_hints: dict[str, object] = Field(default_factory=dict)
    items: list[EditionItemSpec] = Field(default_factory=list)


class EditionSpec(BaseModel):
    model_config = ConfigDict(extra="forbid")

    edition_id: str
    club_id: str
    business_date: str
    profile_id: str
    profile_version: str
    input_snapshot_id: str
    context_snapshot_id: str | None = None
    schema_version: str = "1"
    config_hash: str = ""
    modules: list[EditionModuleSpec] = Field(default_factory=list)
