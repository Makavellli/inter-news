"""Structured logging redaction tests."""

from __future__ import annotations

import pytest

from club_news.logging_setup import RedactLogProcessor, configure_logging, get_logger


def test_redact_log_processor_hides_secret_keys() -> None:
    processor = RedactLogProcessor()

    event = processor(None, "info", {"event": "ok", "api_key": "x", "nested": {"token": "y"}})

    assert event["event"] == "ok"
    assert event["api_key"] == "***"
    assert event["nested"]["token"] == "***"


def test_configured_logger_redacts_and_binds_context(capsys: pytest.CaptureFixture[str]) -> None:
    configure_logging("INFO", run_id="run-1", club_id="inter")

    get_logger("test").info("hello", api_key="super-secret")

    output = capsys.readouterr().out
    assert "run-1" in output
    assert "inter" in output
    assert "super-secret" not in output
    assert "***" in output
