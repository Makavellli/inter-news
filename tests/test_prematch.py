from datetime import date

import pytest
from pydantic import ValidationError

from club_news.prematch import Preview, render_preview


def test_local_prematch_preview_uses_only_cutoff_safe_results() -> None:
    source = "https://example.org/match"
    preview = Preview.model_validate(
        {
            "schema_version": 1,
            "fixture_key": "example-match",
            "competition": "示例联赛",
            "venue": "示例球场",
            "kickoff": "2026-11-08T18:00:00+01:00",
            "schedule_source": source,
            "as_of": "2026-11-04T20:40:00+08:00",
            "local_timezone": "Europe/Rome",
            "reader_timezone": "Asia/Shanghai",
            "reader_time_label": "北京时间",
            "title": "示例前瞻",
            "home": {
                "name": "甲队",
                "recent_league": [
                    {
                        "played_on": "2026-11-02",
                        "opponent": "丙队",
                        "venue": "客场",
                        "goals_for": 3,
                        "goals_against": 1,
                        "source": source,
                    }
                ],
            },
            "away": {
                "name": "乙队",
                "lead_in": {
                    "kickoff": "2026-11-04T21:00:00+01:00",
                    "description": "计划中的周中比赛",
                    "source": source,
                },
            },
            "sections": [{"heading": "观察点", "text": "观察中场接应。", "sources": [source]}],
        }
    )

    draft = render_preview(preview)
    assert "北京时间11月9日 (周一) 01:00" in draft
    assert "近1轮 1胜0平0负 · 进3球、失1球" in draft
    assert "计划中的周中比赛距本场约93小时" in draft
    assert "近期联赛赛果待补" in draft
    assert f"[出处1]({source})" in draft

    preview.home.recent_league[0].played_on = date(2026, 11, 4)
    with pytest.raises(ValidationError, match="未经时点确认的赛果"):
        Preview.model_validate(preview.model_dump())
