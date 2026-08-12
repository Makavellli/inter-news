"""Web API 的稳定 DTO。"""

from __future__ import annotations

from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field


class ParameterSpec(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: str
    label: str
    type: Literal["string", "integer", "number", "boolean", "date", "datetime", "select", "list"]
    required: bool = False
    default: Any = None
    description: str = ""
    choices: list[str] = Field(default_factory=list)
    minimum: float | None = None
    maximum: float | None = None
    sensitive: bool = False


class OperationCapability(BaseModel):
    model_config = ConfigDict(extra="forbid")

    id: str
    cli_command: str
    label: str
    description: str
    group: str
    kind: Literal["query", "command"]
    risk: Literal["read", "low", "medium", "high"]
    background: bool
    network: bool = False
    permission: str = "viewer"
    parameters: list[ParameterSpec] = Field(default_factory=list)


class StageCapability(BaseModel):
    model_config = ConfigDict(extra="forbid")

    id: str
    label: str
    description: str
    input_types: list[str]
    output_types: list[str]
    config_sections: list[str]
    side_effects: list[str]
    supports_resume: bool = True
    supports_retry: bool = True


class OperationCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    operation_id: str
    club_id: str | None = None
    business_date: str | None = None
    parameters: dict[str, Any] = Field(default_factory=dict)
    actor: str = Field(default="local-admin", min_length=1, max_length=64)
    reason: str | None = Field(default=None, max_length=2000)
    idempotency_key: str | None = Field(default=None, max_length=128)


class Page(BaseModel):
    model_config = ConfigDict(extra="forbid")

    items: list[dict[str, Any]]
    total: int
    page: int
    page_size: int
