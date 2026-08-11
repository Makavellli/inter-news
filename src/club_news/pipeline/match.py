"""Phase 16: 结构化赛程/阵容/国脚数据与 fixture 驱动 Context。"""

from __future__ import annotations

from datetime import UTC, date, datetime, time, timedelta
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from club_news.config.models import MatchConfig
from club_news.storage.models import (
    FixtureRecord,
    LineupRecord,
    NationalTeamCallupRecord,
    PlayerAppearanceRecord,
    SquadMembershipRecord,
)


def upsert_fixture(
    session: Session,
    *,
    club_id: str,
    competition: str,
    home_club: str,
    away_club: str,
    kickoff_at: datetime,
    status: str = "scheduled",
    home_score: int | None = None,
    away_score: int | None = None,
    round_label: str | None = None,
    external_id: str | None = None,
    source_url: str | None = None,
) -> FixtureRecord:
    """幂等写入赛程: 同一身份(对阵+开球时间)修订只更新, 不产生重复。"""
    fixture = session.scalar(
        select(FixtureRecord).where(
            FixtureRecord.club_id == club_id,
            FixtureRecord.competition == competition,
            FixtureRecord.home_club == home_club,
            FixtureRecord.away_club == away_club,
            FixtureRecord.kickoff_at == kickoff_at,
        )
    )
    if fixture is None:
        fixture = FixtureRecord(
            club_id=club_id,
            competition=competition,
            home_club=home_club,
            away_club=away_club,
            kickoff_at=kickoff_at,
            status=status,
            home_score=home_score,
            away_score=away_score,
            round_label=round_label,
            external_id=external_id,
            source_url=source_url,
        )
        session.add(fixture)
    else:
        fixture.status = status
        if home_score is not None:
            fixture.home_score = home_score
        if away_score is not None:
            fixture.away_score = away_score
        if round_label:
            fixture.round_label = round_label
        if external_id:
            fixture.external_id = external_id
        if source_url:
            fixture.source_url = source_url
    session.flush()
    return fixture


def add_lineup_rows(
    session: Session,
    *,
    fixture_id: str,
    club: str,
    players: list[dict[str, Any]],
    source_url: str | None = None,
) -> int:
    """写入一场比赛的一队名单(按 fixture+club+player 幂等更新)。"""
    created = 0
    for entry in players:
        player_name = entry["player_name"]
        existing = session.scalar(
            select(LineupRecord).where(
                LineupRecord.fixture_id == fixture_id,
                LineupRecord.club == club,
                LineupRecord.player_name == player_name,
            )
        )
        if existing is None:
            existing = LineupRecord(fixture_id=fixture_id, club=club, player_name=player_name)
            session.add(existing)
            created += 1
        existing.position = entry.get("position")
        existing.shirt_number = entry.get("shirt_number")
        existing.is_starting = bool(entry.get("is_starting", True))
        if source_url:
            existing.source_url = source_url
    session.flush()
    return created


def add_appearance(
    session: Session,
    *,
    fixture_id: str,
    club: str,
    player_name: str,
    minutes: int | None = None,
    goals: int = 0,
    assists: int = 0,
    events: list[dict[str, Any]] | None = None,
    source_url: str | None = None,
) -> PlayerAppearanceRecord:
    """写入球员单场出场(幂等更新统计, 口径由 source_url 记录引用)。"""
    row = session.scalar(
        select(PlayerAppearanceRecord).where(
            PlayerAppearanceRecord.fixture_id == fixture_id,
            PlayerAppearanceRecord.club == club,
            PlayerAppearanceRecord.player_name == player_name,
        )
    )
    if row is None:
        row = PlayerAppearanceRecord(fixture_id=fixture_id, club=club, player_name=player_name)
        session.add(row)
    row.minutes = minutes
    row.goals = goals
    row.assists = assists
    row.events = events or []
    if source_url:
        row.source_url = source_url
    session.flush()
    return row


def add_squad_membership(
    session: Session,
    *,
    club_id: str,
    player_name: str,
    valid_from: datetime,
    team_scope: str = "first_team",
    valid_to: datetime | None = None,
    external_id: str | None = None,
) -> SquadMembershipRecord:
    """写入球员-俱乐部归属(幂等), 用于国脚模块的成员过滤。"""
    row = session.scalar(
        select(SquadMembershipRecord).where(
            SquadMembershipRecord.club_id == club_id,
            SquadMembershipRecord.player_name == player_name,
            SquadMembershipRecord.valid_from == valid_from,
        )
    )
    if row is None:
        row = SquadMembershipRecord(
            club_id=club_id,
            player_name=player_name,
            valid_from=valid_from,
            team_scope=team_scope,
            valid_to=valid_to,
            external_id=external_id,
        )
        session.add(row)
    else:
        row.team_scope = team_scope
        row.valid_to = valid_to
        if external_id:
            row.external_id = external_id
    session.flush()
    return row


def add_callup(
    session: Session,
    *,
    club_id: str,
    player_name: str,
    national_team: str,
    valid_from: datetime,
    status: str = "called_up",
    competition: str | None = None,
    valid_to: datetime | None = None,
    source_url: str | None = None,
) -> NationalTeamCallupRecord:
    """写入国脚征召/退队/回归(幂等, 状态变化更新原记录)。"""
    row = session.scalar(
        select(NationalTeamCallupRecord).where(
            NationalTeamCallupRecord.club_id == club_id,
            NationalTeamCallupRecord.player_name == player_name,
            NationalTeamCallupRecord.national_team == national_team,
            NationalTeamCallupRecord.valid_from == valid_from,
        )
    )
    if row is None:
        row = NationalTeamCallupRecord(
            club_id=club_id,
            player_name=player_name,
            national_team=national_team,
            valid_from=valid_from,
            status=status,
            competition=competition,
            valid_to=valid_to,
            source_url=source_url,
        )
        session.add(row)
    else:
        row.status = status
        row.competition = competition
        row.valid_to = valid_to
        if source_url:
            row.source_url = source_url
    session.flush()
    return row


def fixture_context_signals(
    session: Session,
    *,
    club_id: str,
    business_date: str,
    rules: MatchConfig,
    now: datetime | None = None,
) -> dict[str, tuple[float, dict[str, Any]]]:
    """由赛程/国脚征召生成可叠加 Context 信号(weight + 证据)。"""
    now = now or datetime.now(UTC)
    day_start = datetime.combine(date.fromisoformat(business_date), time.min, tzinfo=UTC)
    day_end = day_start + timedelta(days=1)
    fixtures = list(
        session.scalars(
            select(FixtureRecord).where(
                FixtureRecord.club_id == club_id,
                FixtureRecord.kickoff_at >= day_start - timedelta(hours=rules.pre_match_hours),
                FixtureRecord.kickoff_at <= day_end + timedelta(hours=rules.post_match_hours),
            )
        )
    )
    signals: dict[str, tuple[float, dict[str, Any]]] = {}

    def _bump(context_id: str, weight: float, evidence: dict[str, Any]) -> None:
        current = signals.get(context_id)
        if current is None or weight > current[0]:
            signals[context_id] = (weight, evidence)

    for fixture in fixtures:
        hours_to_kickoff = (fixture.kickoff_at - now).total_seconds() / 3600.0
        if fixture.status == "live":
            _bump(
                "matchday",
                rules.matchday_weight,
                {"source": "fixture", "fixture_id": fixture.id, "status": "live"},
            )
        elif fixture.status == "finished":
            _bump(
                "post_match",
                rules.post_match_weight,
                {
                    "source": "fixture",
                    "fixture_id": fixture.id,
                    "home_score": fixture.home_score,
                    "away_score": fixture.away_score,
                },
            )
        elif 0 <= hours_to_kickoff <= rules.pre_match_hours:
            _bump(
                "pre_match",
                rules.pre_match_weight,
                {
                    "source": "fixture",
                    "fixture_id": fixture.id,
                    "hours_to_kickoff": round(hours_to_kickoff, 2),
                },
            )

    active_callups = session.scalar(
        select(func.count())
        .select_from(NationalTeamCallupRecord)
        .where(
            NationalTeamCallupRecord.club_id == club_id,
            NationalTeamCallupRecord.status == "called_up",
            NationalTeamCallupRecord.valid_from <= now,
            (NationalTeamCallupRecord.valid_to.is_(None))
            | (NationalTeamCallupRecord.valid_to >= now),
        )
    )
    if active_callups:
        _bump(
            "international_break",
            rules.callup_context_weight,
            {"source": "callup", "active_callups": int(active_callups)},
        )
    return signals


def active_squad_players(
    session: Session, *, club_id: str, now: datetime | None = None
) -> set[str]:
    """当前有效俱乐部成员(国脚模块只包含这些球员)。"""
    now = now or datetime.now(UTC)
    rows = session.scalars(
        select(SquadMembershipRecord.player_name).where(
            SquadMembershipRecord.club_id == club_id,
            SquadMembershipRecord.valid_from <= now,
            (SquadMembershipRecord.valid_to.is_(None)) | (SquadMembershipRecord.valid_to >= now),
        )
    )
    return set(rows)
