"""Shadow-run evaluation metrics and CLI tests."""

from __future__ import annotations

import json
from pathlib import Path

from club_news.pipeline.evaluate import (
    EvaluationInputs,
    compute_metrics,
    latest_evaluation,
    save_evaluation,
)
from club_news.storage.db import create_engine, create_session_factory
from club_news.storage.migrations import upgrade_to_head


def test_compute_metrics() -> None:
    metrics = compute_metrics(
        EvaluationInputs(
            gold_count=8,
            captured_count=7,
            overlaps=7,
            duplicate_story_count=1,
            fact_errors=0,
            serious_errors=0,
        )
    )

    assert metrics["recall"] == 0.875
    assert metrics["precision"] == 1.0
    assert metrics["duplicate_rate"] == round(1 / 7, 4)
    assert metrics["fact_error_rate"] == 0.0


def test_save_and_latest_evaluation(tmp_config_dir: Path, tmp_db_url: str) -> None:
    upgrade_to_head(tmp_db_url)
    session_factory = create_session_factory(create_engine(tmp_db_url))
    inputs = EvaluationInputs(
        gold_count=8,
        captured_count=7,
        overlaps=7,
        duplicate_story_count=1,
        fact_errors=0,
        serious_errors=0,
        note="shadow run day 1",
    )

    with session_factory() as session:
        save_evaluation(
            session,
            club_id="inter",
            report_date="2026-08-10",
            inputs=inputs,
            metrics=compute_metrics(inputs),
        )
        session.commit()

    with session_factory() as session:
        record = latest_evaluation(session, club_id="inter")
        assert record is not None
        assert record.report_date == "2026-08-10"
        assert record.recall == 0.875
        assert record.serious_errors == 0


def test_evaluate_and_quality_cli(tmp_config_dir: Path, tmp_db_url: str, tmp_path: Path) -> None:
    from typer.testing import CliRunner

    from club_news.cli import app

    gold_path = tmp_path / "gold.json"
    gold_path.write_text(
        json.dumps(
            {
                "gold_count": 8,
                "captured_count": 7,
                "overlaps": 7,
                "duplicate_story_count": 1,
                "fact_errors": 0,
                "serious_errors": 0,
            }
        ),
        encoding="utf-8",
    )
    runner = CliRunner()

    evaluate = runner.invoke(
        app,
        [
            "evaluate",
            "--gold",
            str(gold_path),
            "--date",
            "2026-08-10",
            "--config-dir",
            str(tmp_config_dir),
        ],
    )
    assert evaluate.exit_code == 0
    assert "已记录" in evaluate.stdout
    assert "[PASS]" in evaluate.stdout

    quality = runner.invoke(app, ["quality", "--config-dir", str(tmp_config_dir)])
    assert quality.exit_code == 0
    assert "2026-08-10" in quality.stdout
