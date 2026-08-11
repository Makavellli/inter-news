"""Phase 16: 赛程/阵容/国脚数据与 fixture 驱动 Context 测试。"""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from pathlib import Path

from sqlalchemy import func, select
from sqlalchemy.orm import Session, sessionmaker

from club_news.config.loader import load_config
from club_news.pipeline.context import build_editorial_contexts
from club_news.pipeline.match import (
    active_squad_players,
    add_callup,
    add_lineup_rows,
    add_squad_membership,
    fixture_context_signals,
    upsert_fixture,
)
from club_news.storage.db import create_engine, create_session_factory
from club_news.storage.migrations import upgrade_to_head
from club_news.storage.models import EditorialContextRecord, FixtureRecord, LineupRecord

NOW = datetime.now(UTC)
DATE = NOW.date().isoformat()


def _context_weights(session: Session) -> dict[str, float]:
    """读取当日 Context 权重(测试辅助)。"""
    return {
        str(context_id): float(weight)
        for context_id, weight in session.execute(
            select(EditorialContextRecord.context_id, EditorialContextRecord.weight)
        ).all()
    }


def _seed(tmp_db_url: str) -> sessionmaker[Session]:
    upgrade_to_head(tmp_db_url)
    return create_session_factory(create_engine(tmp_db_url))


def test_fixture_upsert_is_idempotent(tmp_config_dir: Path, tmp_db_url: str) -> None:
    """同一对阵+开球时间修订只更新, 不产生重复比赛。"""
    session_factory = _seed(tmp_db_url)
    kickoff = NOW + timedelta(hours=2)
    with session_factory() as session:
        first = upsert_fixture(
            session,
            club_id="inter",
            competition="Serie A",
            home_club="Inter",
            away_club="Milan",
            kickoff_at=kickoff,
            source_url="https://example.com/fixture/1",
        )
        session.commit()
        fixture_id = first.id
        second = upsert_fixture(
            session,
            club_id="inter",
            competition="Serie A",
            home_club="Inter",
            away_club="Milan",
            kickoff_at=kickoff,
            status="finished",
            home_score=2,
            away_score=1,
        )
        session.commit()
        assert second.id == fixture_id
        assert session.scalar(select(func.count()).select_from(FixtureRecord)) == 1
        assert second.status == "finished"
        assert second.home_score == 2


def test_fixture_drives_pre_match_and_matchday_context(
    tmp_config_dir: Path, tmp_db_url: str
) -> None:
    """赛程自动驱动 pre_match/matchday/post_match Context。"""
    bundle = load_config(tmp_config_dir)
    session_factory = _seed(tmp_db_url)
    kickoff = NOW + timedelta(hours=2)
    with session_factory() as session:
        upsert_fixture(
            session,
            club_id="inter",
            competition="Serie A",
            home_club="Inter",
            away_club="Juventus",
            kickoff_at=kickoff,
            source_url="https://example.com/fixture/2",
        )
        build_editorial_contexts(
            session,
            club_id="inter",
            business_date=DATE,
            rules=bundle.contexts,
            match_rules=bundle.match,
        )
        session.commit()
        weights = _context_weights(session)
        assert weights["pre_match"] == 0.7

        # 比赛进行中 -> matchday 覆盖
        upsert_fixture(
            session,
            club_id="inter",
            competition="Serie A",
            home_club="Inter",
            away_club="Juventus",
            kickoff_at=kickoff,
            status="live",
        )
        build_editorial_contexts(
            session,
            club_id="inter",
            business_date=DATE,
            rules=bundle.contexts,
            match_rules=bundle.match,
        )
        session.commit()
        weights = _context_weights(session)
        assert weights["matchday"] == 0.9

        # 完赛 -> post_match
        upsert_fixture(
            session,
            club_id="inter",
            competition="Serie A",
            home_club="Inter",
            away_club="Juventus",
            kickoff_at=kickoff,
            status="finished",
            home_score=1,
            away_score=0,
        )
        build_editorial_contexts(
            session,
            club_id="inter",
            business_date=DATE,
            rules=bundle.contexts,
            match_rules=bundle.match,
        )
        session.commit()
        weights = _context_weights(session)
        assert weights["post_match"] == 0.8


def test_callup_triggers_international_break_context(tmp_config_dir: Path, tmp_db_url: str) -> None:
    """有效国脚征召触发 international_break Context。"""
    bundle = load_config(tmp_config_dir)
    session_factory = _seed(tmp_db_url)
    with session_factory() as session:
        add_callup(
            session,
            club_id="inter",
            player_name="Lautaro Martinez",
            national_team="Argentina",
            valid_from=NOW,
            competition="World Cup",
            source_url="https://example.com/callup/1",
        )
        build_editorial_contexts(
            session,
            club_id="inter",
            business_date=DATE,
            rules=bundle.contexts,
            match_rules=bundle.match,
        )
        session.commit()
        row = session.scalar(
            select(EditorialContextRecord).where(
                EditorialContextRecord.context_id == "international_break"
            )
        )
        assert row is not None
        assert row.weight == 0.6
        assert row.evidence["fixture"]["source"] == "callup"


def test_lineup_and_squad_scope(tmp_config_dir: Path, tmp_db_url: str) -> None:
    """名单幂等写入; 国脚模块只包含有效俱乐部成员。"""
    session_factory = _seed(tmp_db_url)
    kickoff = NOW + timedelta(hours=2)
    with session_factory() as session:
        fixture = upsert_fixture(
            session,
            club_id="inter",
            competition="Serie A",
            home_club="Inter",
            away_club="Roma",
            kickoff_at=kickoff,
        )
        add_lineup_rows(
            session,
            fixture_id=fixture.id,
            club="home",
            players=[
                {"player_name": "Lautaro Martinez", "position": "ST", "shirt_number": 10},
                {
                    "player_name": "Hakan Calhanoglu",
                    "position": "MF",
                    "shirt_number": 20,
                    "is_starting": False,
                },
            ],
            source_url="https://example.com/lineup/1",
        )
        add_lineup_rows(
            session,
            fixture_id=fixture.id,
            club="home",
            players=[{"player_name": "Lautaro Martinez", "position": "ST", "shirt_number": 10}],
            source_url="https://example.com/lineup/1",
        )
        add_squad_membership(
            session,
            club_id="inter",
            player_name="Lautaro Martinez",
            valid_from=NOW,
            team_scope="first_team",
        )
        session.commit()
        assert session.scalar(select(func.count()).select_from(LineupRecord)) == 2
        squad = active_squad_players(session, club_id="inter")
        assert "Lautaro Martinez" in squad
        assert "Hakan Calhanoglu" not in squad  # 未录入归属, 不能进入国脚模块
        # 征召只对有效成员生效(模块过滤依据)
        from club_news.config.models import MatchConfig

        fixture_signals = fixture_context_signals(
            session, club_id="inter", business_date=DATE, rules=MatchConfig()
        )
        assert "pre_match" in fixture_signals
