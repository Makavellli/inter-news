"""Render a local match preview from an editor's frozen source notes."""

from __future__ import annotations

import argparse
from datetime import UTC, date, datetime
from pathlib import Path
from typing import Annotated, Literal
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from pydantic import AwareDatetime, BaseModel, ConfigDict, Field, HttpUrl, model_validator

Label = Annotated[str, Field(min_length=1, pattern=r"^[^\r\n|]+$")]
Count = Annotated[int, Field(strict=True, ge=0)]


class PreviewInput(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)


class Result(PreviewInput):
    played_on: date
    opponent: Label
    venue: Literal["主场", "客场", "中立场"]
    goals_for: Count
    goals_against: Count
    source: HttpUrl


class Standing(PreviewInput):
    rank: Annotated[int, Field(gt=0)]
    played: Count
    points: int
    goals_for: Count
    goals_against: Count
    source: HttpUrl


class LeadIn(PreviewInput):
    kickoff: AwareDatetime
    description: Label
    source: HttpUrl


class Team(PreviewInput):
    name: Label
    standing: Standing | None = None
    recent_league: Annotated[list[Result], Field(max_length=5)] = Field(default_factory=list)
    lead_in: LeadIn | None = None


class Section(PreviewInput):
    heading: Label
    text: Annotated[str, Field(min_length=1)]
    sources: Annotated[list[HttpUrl], Field(min_length=1)]


class Preview(PreviewInput):
    schema_version: Literal[1]
    fixture_key: Label
    competition: Label
    venue: Label
    kickoff: AwareDatetime
    schedule_source: HttpUrl
    as_of: AwareDatetime
    local_timezone: str
    reader_timezone: str
    reader_time_label: Label
    title: Label
    home: Team
    away: Team
    sections: Annotated[list[Section], Field(min_length=1)]

    @model_validator(mode="after")
    def check_cutoff(self) -> Preview:
        if self.as_of >= self.kickoff:
            raise ValueError("资料截止时间必须早于开球")
        if self.home.name == self.away.name:
            raise ValueError("主客队必须不同")
        local_date = self.as_of.astimezone(ZoneInfo(self.local_timezone)).date()
        for team in (self.home, self.away):
            # ponytail: date-only results are limited to prior local days in this prototype.
            dates = {result.played_on for result in team.recent_league}
            if len(dates) != len(team.recent_league) or any(day >= local_date for day in dates):
                raise ValueError(f"{team.name} 近期联赛含重复日期或未经时点确认的赛果")
            if team.lead_in and team.lead_in.kickoff >= self.kickoff:
                raise ValueError(f"{team.name} 的前序赛程必须早于本场开球")
        return self


def _display_time(value: datetime, timezone: str) -> str:
    local = value.astimezone(ZoneInfo(timezone))
    weekday = "一二三四五六日"[local.weekday()]
    return f"{local.month}月{local.day}日 (周{weekday}) {local:%H:%M}"


def render_preview(preview: Preview) -> str:
    kickoff = _display_time(preview.kickoff, preview.reader_timezone)
    local = _display_time(preview.kickoff, preview.local_timezone)
    cutoff = _display_time(preview.as_of, preview.reader_timezone)
    lines = [
        f"# {preview.title}",
        "",
        f"{preview.competition} · {preview.home.name} vs {preview.away.name} · {preview.venue}",
        "",
        f"**{preview.reader_time_label}{kickoff}开球** · 比赛地{local}。"
        f"[官方赛程]({preview.schedule_source})",
        "",
        f"> 赛前试稿 · 资料截至{preview.reader_time_label}{cutoff}。",
    ]
    for section in preview.sections:
        sources = " · ".join(f"[出处{i}]({url})" for i, url in enumerate(section.sources, 1))
        lines.extend(["", f"## {section.heading}", "", section.text, "", sources])

    lines.extend(["", "## 数据速查", ""])
    for team in (preview.home, preview.away):
        lines.extend([f"### {team.name}", ""])
        if (standing := team.standing) is not None:
            lines.append(
                f"- 联赛第{standing.rank} · {standing.played}场{standing.points}分 · "
                f"进{standing.goals_for}球、失{standing.goals_against}球。"
                f"[积分榜]({standing.source})"
            )
        if (lead_in := team.lead_in) is not None:
            hours = preview.kickoff.astimezone(UTC) - lead_in.kickoff.astimezone(UTC)
            lines.append(
                f"- {lead_in.description}距本场约{hours.total_seconds() / 3600:g}小时"
                f" (开球间隔)。[赛程]({lead_in.source})"
            )
        recent = sorted(team.recent_league, key=lambda result: result.played_on, reverse=True)
        if not recent:
            lines.extend(["- 近期联赛赛果待补。", ""])
            continue
        wins = sum(result.goals_for > result.goals_against for result in recent)
        draws = sum(result.goals_for == result.goals_against for result in recent)
        gf = sum(result.goals_for for result in recent)
        ga = sum(result.goals_against for result in recent)
        lines.append(
            f"- 所录近{len(recent)}轮 {wins}胜{draws}平{len(recent) - wins - draws}负 · "
            f"进{gf}球、失{ga}球。比分以本队在前。日期按比赛地。"
        )
        for result in recent:
            lines.append(
                f"  - {result.played_on:%m-%d} {result.venue}对{result.opponent} "
                f"{result.goals_for}-{result.goals_against} [赛果]({result.source})"
            )
        lines.append("")
    return "\n".join(lines).rstrip() + "\n"


def main() -> None:
    parser = argparse.ArgumentParser(description="从本地资料快照生成独立赛前试稿")
    parser.add_argument("snapshot", type=Path, help="人工核验的 JSON 资料快照")
    parser.add_argument("--output", type=Path, help="新建 Markdown 文件。省略时输出到终端")
    args = parser.parse_args()
    try:
        preview = Preview.model_validate_json(args.snapshot.read_bytes())
        draft = render_preview(preview)
        if args.output is None:
            print(draft, end="")
        else:
            with args.output.open("x", encoding="utf-8", newline="\n") as output:
                output.write(draft)
    except (OSError, ValueError, ZoneInfoNotFoundError) as exc:
        parser.error(str(exc))


if __name__ == "__main__":
    main()
