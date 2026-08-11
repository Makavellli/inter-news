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


def add_artifact_input(
    session: Session,
    *,
    output_artifact_id: str,
    input_artifact_id: str,
    role: str,
) -> StageArtifactInputRecord:
    """记录 Artifact DAG 边(output 使用了哪个 input)。"""
    edge = StageArtifactInputRecord(
        output_artifact_id=output_artifact_id,
        input_artifact_id=input_artifact_id,
        role=role,
    )
    session.add(edge)
    session.flush()
    return edge
