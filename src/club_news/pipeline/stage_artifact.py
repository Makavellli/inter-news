"""阶段 Artifact 记录与 DAG 边(Phase 11)。"""

from __future__ import annotations

from sqlalchemy import select
from sqlalchemy.orm import Session

from club_news.storage.models import StageArtifactInputRecord, StageArtifactRecord


def record_artifact(
    session: Session,
    *,
    artifact_type: str,
    scope_key: str,
    content_hash: str,
    contract_version: str = "1",
    storage_ref: str | None = None,
    config_hash: str | None = None,
    job_run_id: str | None = None,
    stage_run_id: str | None = None,
) -> StageArtifactRecord:
    """幂等记录一个阶段产物(内容 hash 相同的重复产物不重复入库)。"""
    existing = session.scalar(
        select(StageArtifactRecord).where(
            StageArtifactRecord.artifact_type == artifact_type,
            StageArtifactRecord.scope_key == scope_key,
            StageArtifactRecord.contract_version == contract_version,
            StageArtifactRecord.content_hash == content_hash,
        )
    )
    if existing is not None:
        return existing
    artifact = StageArtifactRecord(
        job_run_id=job_run_id,
        stage_run_id=stage_run_id,
        artifact_type=artifact_type,
        contract_version=contract_version,
        scope_key=scope_key,
        content_hash=content_hash,
        storage_ref=storage_ref,
        config_hash=config_hash,
    )
    session.add(artifact)
    session.flush()
    return artifact


PROTECTED_ARTIFACT_TYPES = ("input_snapshot", "edition", "render")


def prune_stage_artifacts(
    session: Session,
    *,
    before: object,
    dry_run: bool = False,
) -> list[StageArtifactRecord]:
    """清理超过保留期且不再被引用的中间 Artifact(不清理契约产物)。

    ??????? Artifact ?????????????; input_snapshot?
    edition?render ??????????, ????? review/publication ???
    """
    edges = list(session.scalars(select(StageArtifactInputRecord)))
    linked = {edge.input_artifact_id for edge in edges} | {
        edge.output_artifact_id for edge in edges
    }
    rows = list(
        session.scalars(select(StageArtifactRecord).where(StageArtifactRecord.created_at < before))
    )
    candidates = [
        row
        for row in rows
        if row.id not in linked and row.artifact_type not in PROTECTED_ARTIFACT_TYPES
    ]
    if not dry_run:
        for row in candidates:
            session.delete(row)
        session.flush()
    return candidates


def add_artifact_input(
    session: Session,
    *,
    output_artifact_id: str,
    input_artifact_id: str,
    role: str,
) -> StageArtifactInputRecord:
    """记录 Artifact DAG 边(output 使用了哪个 input), 幂等不重复建边。"""
    existing = session.scalar(
        select(StageArtifactInputRecord).where(
            StageArtifactInputRecord.output_artifact_id == output_artifact_id,
            StageArtifactInputRecord.input_artifact_id == input_artifact_id,
            StageArtifactInputRecord.role == role,
        )
    )
    if existing is not None:
        return existing
    edge = StageArtifactInputRecord(
        output_artifact_id=output_artifact_id,
        input_artifact_id=input_artifact_id,
        role=role,
    )
    session.add(edge)
    session.flush()
    return edge
