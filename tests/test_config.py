"""Configuration loading, validation and redaction tests."""

from __future__ import annotations

from pathlib import Path

import pytest

from club_news.config.loader import ConfigLoadError, load_config
from club_news.config.redaction import redact, redact_yaml
from tests.conftest import write_yaml


def test_repo_config_loads(repo_config_dir: Path) -> None:
    bundle = load_config(repo_config_dir)

    assert bundle.schema_version == 1
    assert bundle.app.default_club == "inter"
    assert [club.id for club in bundle.clubs] == ["inter"]
    assert {source.id for source in bundle.sources if source.enabled} == {
        "inter_official_news",
        "fcinternews",
        "football_italia",
    }
    football_italia = next(source for source in bundle.sources if source.id == "football_italia")
    assert football_italia.type == "rss"
    assert str(football_italia.feed_url) == "https://football-italia.net/category/teams/inter/feed/"
    assert bundle.scoring.confidence.publisher_confidence[football_italia.id] == 0.60


def test_missing_file_is_rejected(tmp_path: Path) -> None:
    write_yaml(tmp_path / "app.yaml", {"schema_version": 1, "status": "draft"})

    with pytest.raises(ConfigLoadError, match="missing config file"):
        load_config(tmp_path)


def test_schema_version_mismatch_is_rejected(tmp_config_dir: Path) -> None:
    path = tmp_config_dir / "clubs.yaml"
    path.write_text(
        path.read_text(encoding="utf-8").replace("schema_version: 1", "schema_version: 2"),
        encoding="utf-8",
    )

    with pytest.raises(ConfigLoadError, match="schema_version mismatch"):
        load_config(tmp_config_dir)


def test_duplicate_source_id_is_rejected(tmp_config_dir: Path) -> None:
    path = tmp_config_dir / "sources.yaml"
    source = {
        "id": "inter_official_news",
        "club_id": "inter",
        "name": "Duplicate",
        "type": "webpage",
    }
    data = {
        "schema_version": 1,
        "status": "draft",
        "sources": [source, source],
    }
    write_yaml(path, data)

    with pytest.raises(ConfigLoadError, match="duplicate source id"):
        load_config(tmp_config_dir)


def test_unknown_club_reference_is_rejected(tmp_config_dir: Path) -> None:
    path = tmp_config_dir / "sources.yaml"
    write_yaml(
        path,
        {
            "schema_version": 1,
            "status": "draft",
            "sources": [
                {
                    "id": "milan_news",
                    "club_id": "milan",
                    "name": "Milan News",
                    "type": "rss",
                }
            ],
        },
    )

    with pytest.raises(ConfigLoadError, match="unknown club_id"):
        load_config(tmp_config_dir)


def test_invalid_timezone_is_rejected(tmp_config_dir: Path) -> None:
    path = tmp_config_dir / "clubs.yaml"
    path.write_text(
        path.read_text(encoding="utf-8").replace("Europe/Rome", "Mars/Olympus"),
        encoding="utf-8",
    )

    with pytest.raises(ConfigLoadError, match="unknown timezone"):
        load_config(tmp_config_dir)


def test_unknown_default_club_is_rejected(tmp_config_dir: Path) -> None:
    path = tmp_config_dir / "app.yaml"
    path.write_text(
        path.read_text(encoding="utf-8").replace("default_club: inter", "default_club: milan"),
        encoding="utf-8",
    )

    with pytest.raises(ConfigLoadError, match="default_club"):
        load_config(tmp_config_dir)


def test_redact_hides_secret_values() -> None:
    value = {"api_key": "abc", "name": "Inter", "nested": {"token": "xyz"}}

    redacted = redact(value)

    assert redacted["api_key"] == "***"
    assert redacted["nested"]["token"] == "***"
    assert redacted["name"] == "Inter"


def test_redact_preserves_non_secret_token_count_settings() -> None:
    value = {
        "min_shared_tokens": 2,
        "max_tokens": 2048,
        "api_key": "secret-value",
        "refresh-token": "secret-token",
    }

    assert redact(value) == {
        "min_shared_tokens": 2,
        "max_tokens": 2048,
        "api_key": "***",
        "refresh-token": "***",
    }


def test_redact_yaml_hides_secret_values(tmp_config_dir: Path) -> None:
    bundle = load_config(tmp_config_dir)

    output = redact_yaml(bundle.model_dump(mode="json"))

    assert "secret-value" not in output
    assert "***" in output
