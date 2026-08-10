"""采集与流水线进度跟踪: 实时写入 outputs/<date>/inter/progress.json。"""

from __future__ import annotations

import json
import os
import threading
from dataclasses import asdict, dataclass, field
from datetime import UTC, datetime
from pathlib import Path
from typing import Any


def _utcnow_iso() -> str:
    return datetime.now(UTC).isoformat(timespec="seconds")


@dataclass
class SourceProgress:
    source_id: str
    status: str = "pending"  # pending | running | success | failed
    items: int = 0
    error: str | None = None
    updated_at: str = ""


@dataclass
class ProgressSnapshot:
    run_id: str
    club_id: str
    report_date: str
    stage: str | None = None
    stage_index: int = 0
    stage_total: int = 0
    sources: list[SourceProgress] = field(default_factory=list)
    updated_at: str = ""


class ProgressTracker:
    """把当前阶段与各信源进度原子写入 JSON, 供 CLI/人工实时查看。"""

    def __init__(
        self,
        path: Path,
        *,
        run_id: str,
        club_id: str,
        report_date: str,
        stages: list[str],
    ) -> None:
        self._path = path
        self._lock = threading.Lock()
        self._snapshot = ProgressSnapshot(
            run_id=run_id,
            club_id=club_id,
            report_date=report_date,
            stage_total=len(stages),
        )
        self._write()

    def begin_stage(self, name: str, index: int) -> None:
        with self._lock:
            self._snapshot.stage = name
            self._snapshot.stage_index = index
            self._snapshot.updated_at = _utcnow_iso()
            self._write()

    def begin_source(self, source_id: str) -> None:
        with self._lock:
            self._snapshot.sources.append(
                SourceProgress(source_id=source_id, status="running", updated_at=_utcnow_iso())
            )
            self._snapshot.updated_at = _utcnow_iso()
            self._write()

    def finish_source(
        self,
        source_id: str,
        *,
        ok: bool,
        items: int = 0,
        error: str | None = None,
    ) -> None:
        with self._lock:
            for source in self._snapshot.sources:
                if source.source_id == source_id:
                    source.status = "success" if ok else "failed"
                    source.items = items
                    source.error = error
                    source.updated_at = _utcnow_iso()
                    break
            self._snapshot.updated_at = _utcnow_iso()
            self._write()

    def snapshot(self) -> dict[str, Any]:
        with self._lock:
            return asdict(self._snapshot)

    def _write(self) -> None:
        """先写临时文件再替换, 避免读取到半截 JSON。"""
        self._path.parent.mkdir(parents=True, exist_ok=True)
        tmp = self._path.with_suffix(self._path.suffix + ".tmp")
        payload = {
            "run_id": self._snapshot.run_id,
            "club_id": self._snapshot.club_id,
            "report_date": self._snapshot.report_date,
            "stage": self._snapshot.stage,
            "stage_index": self._snapshot.stage_index,
            "stage_total": self._snapshot.stage_total,
            "sources": [asdict(source) for source in self._snapshot.sources],
            "updated_at": self._snapshot.updated_at,
        }
        tmp.write_text(
            json.dumps(payload, ensure_ascii=False, indent=2) + "\n",
            encoding="utf-8",
        )
        os.replace(tmp, self._path)
