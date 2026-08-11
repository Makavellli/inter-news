"""实验模式: 同一输入快照 A/B 权重 Edition, 人工裁决并可选写回 YAML。"""

from __future__ import annotations

import json
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import yaml
from sqlalchemy import select
from sqlalchemy.orm import Session

from club_news.config.models import ConfigBundle
from club_news.config.overrides import apply_param_overrides
from club_news.pipeline.classify import classify_stories
from club_news.pipeline.compose import compose_edition
from club_news.pipeline.context import build_editorial_contexts
from club_news.pipeline.rank import rank_stories
from club_news.storage.models import (
    EditionItemRecord,
    EditionModuleRecord,
    ExperimentRunRecord,
)

EXPERIMENT_PROFILE = "daily-default"


@dataclass(frozen=True)
class ExperimentResult:
    experiment_id: str
    base_edition_id: str
    variant_edition_id: str
    base_rules_version: str
    variant_rules_version: str
    override_spec: dict[str, str]


def run_experiment(
    session: Session,
    *,
    bundle: ConfigBundle,
    club_id: str,
    business_date: str,
    outputs_root: Path,
    override_spec: dict[str, str],
    authority_source_ids: set[str] | None = None,
    input_snapshot_id: str = "latest",
) -> ExperimentResult:
    """A/B 对比: base(现配置) 与 variant(覆盖后) 在同一输入快照上各产一份 Edition。"""
    # 先建实验行拿到稳定 ID(用于 variant 规则版本)
    experiment = ExperimentRunRecord(
        club_id=club_id,
        business_date=business_date,
        input_snapshot_id=input_snapshot_id,
        base_edition_id="",
        variant_edition_id="",
        base_rules_version="",
        variant_rules_version="",
        override_spec=override_spec,
        status="running",
    )
    session.add(experiment)
    session.flush()
    exp_key = experiment.id[:8]
    variant_rules_version = f"exp-{exp_key}"

    # 公共前置: 分类与 Context(使用当前配置)
    classify_stories(
        session,
        club_id=club_id,
        rules=bundle.classification,
        authority_source_ids=authority_source_ids,
    )
    build_editorial_contexts(
        session,
        club_id=club_id,
        business_date=business_date,
        rules=bundle.contexts,
        match_rules=bundle.match,
    )

    # base: 现配置 rank + compose
    rank_stories(
        session,
        club_id=club_id,
        business_date=business_date,
        ranking=bundle.ranking,
        editorial=bundle.editorial,
        authority_source_ids=authority_source_ids,
    )
    base_edition = compose_edition(
        session,
        club_id=club_id,
        business_date=business_date,
        outputs_root=outputs_root,
        profile_id=EXPERIMENT_PROFILE,
        profile_version=f"{variant_rules_version}-base",
        input_snapshot_id=input_snapshot_id,
        editorial=bundle.editorial,
        authority_source_ids=authority_source_ids,
    )

    # variant: 覆盖权重后 rank + compose(规则版本不同, 与 base 并存)
    variant_bundle = apply_param_overrides(bundle, override_spec)
    variant_bundle.ranking.rules_version = variant_rules_version
    rank_stories(
        session,
        club_id=club_id,
        business_date=business_date,
        ranking=variant_bundle.ranking,
        editorial=variant_bundle.editorial,
        authority_source_ids=authority_source_ids,
    )
    variant_edition = compose_edition(
        session,
        club_id=club_id,
        business_date=business_date,
        outputs_root=outputs_root,
        profile_id=EXPERIMENT_PROFILE,
        profile_version=f"{variant_rules_version}-variant",
        input_snapshot_id=input_snapshot_id,
        editorial=variant_bundle.editorial,
        authority_source_ids=authority_source_ids,
    )

    experiment.base_edition_id = base_edition.id
    experiment.variant_edition_id = variant_edition.id
    experiment.base_rules_version = bundle.ranking.rules_version
    experiment.variant_rules_version = variant_rules_version
    experiment.base_weights = dict(bundle.ranking.weights)
    experiment.variant_weights = dict(variant_bundle.ranking.weights)
    session.flush()
    return ExperimentResult(
        experiment_id=experiment.id,
        base_edition_id=base_edition.id,
        variant_edition_id=variant_edition.id,
        base_rules_version=bundle.ranking.rules_version,
        variant_rules_version=variant_rules_version,
        override_spec=override_spec,
    )


def decide_experiment(
    session: Session,
    *,
    experiment_id: str,
    winner: str,
    operator: str,
    reason: str | None = None,
    ranking_path: Path | None = None,
    write_back: bool = False,
) -> ExperimentRunRecord:
    """记录人工裁决; write_back=True 时把胜者权重写回 config/ranking.yaml(带备份)。"""
    if winner not in {"base", "variant"}:
        raise ValueError("winner 必须是 base 或 variant")
    experiment = session.get(ExperimentRunRecord, experiment_id)
    if experiment is None:
        raise ValueError(f"experiment not found: {experiment_id}")
    experiment.winner = winner
    experiment.decided_by = operator
    experiment.reason = reason
    experiment.decided_at = datetime.now(UTC)
    experiment.status = "decided"
    if write_back:
        if ranking_path is None:
            raise ValueError("write_back 需要 ranking_path")
        weights = experiment.base_weights if winner == "base" else experiment.variant_weights
        _write_back_ranking(ranking_path, weights, experiment.id)
    session.flush()
    return experiment


def list_experiments(session: Session, *, club_id: str) -> list[ExperimentRunRecord]:
    return list(
        session.scalars(
            select(ExperimentRunRecord)
            .where(ExperimentRunRecord.club_id == club_id)
            .order_by(ExperimentRunRecord.created_at.desc())
        )
    )


def _write_back_ranking(ranking_path: Path, weights: dict[str, float], experiment_id: str) -> None:
    """把权重写回 ranking.yaml; 原文件先备份, 注释不保留(备份可回滚)。"""
    if not ranking_path.is_file():
        raise ValueError(f"ranking 配置不存在: {ranking_path}")
    backup = ranking_path.with_name(
        f"{ranking_path.stem}.bak-{experiment_id[:8]}{ranking_path.suffix}"
    )
    backup.write_text(ranking_path.read_text(encoding="utf-8"), encoding="utf-8")
    data = yaml.safe_load(ranking_path.read_text(encoding="utf-8"))
    if not isinstance(data, dict) or not isinstance(data.get("weights"), dict):
        raise ValueError("ranking.yaml 缺少 weights 映射, 无法写回")
    data["weights"] = {key: float(value) for key, value in weights.items()}
    payload = {
        "schema_version": data.get("schema_version", 1),
        "status": data.get("status", "draft"),
        "rules_version": data.get("rules_version", "1"),
        "tier_order": data.get("tier_order", ["P0", "P1", "P2", "P3", "HOLD"]),
        "weights": data["weights"],
        "freshness": data.get("freshness", {"half_life_hours": 24}),
        "team_scope_weights": data.get("team_scope_weights", {}),
        "strong_rules": data.get("strong_rules", []),
        "default_fan_interest": data.get("default_fan_interest", 0.5),
    }
    ranking_path.write_text(
        yaml.safe_dump(payload, allow_unicode=True, sort_keys=False),
        encoding="utf-8",
    )


def build_comparison_report(session: Session, *, experiment_id: str) -> str:
    """生成 base/variant 两份 Edition 的对比报告(Markdown, 含人工裁决表)。"""
    experiment = session.get(ExperimentRunRecord, experiment_id)
    if experiment is None:
        raise ValueError(f"experiment not found: {experiment_id}")
    base = _edition_spec(session, experiment.base_edition_id)
    variant = _edition_spec(session, experiment.variant_edition_id)
    module_diffs = _diff_modules(base, variant)

    lines = [
        "# A/B 实验对比报告",
        "",
        f"- 实验: `{experiment.id}`",
        f"- 业务日期: {experiment.business_date}",
        f"- 输入快照: `{experiment.input_snapshot_id}`",
        f"- 覆盖参数: {json.dumps(experiment.override_spec, ensure_ascii=False)}",
        f"- base    Edition: `{experiment.base_edition_id}` "
        f"(rules {experiment.base_rules_version})",
        f"- variant Edition: `{experiment.variant_edition_id}` "
        f"(rules {experiment.variant_rules_version})",
        "",
        "## 总览",
        "",
        "| 指标 | base | variant |",
        "| --- | --- | --- |",
        f"| 模块数 | {len(base)} | {len(variant)} |",
        f"| 条目数 | {sum(len(m['items']) for m in base)} "
        f"| {sum(len(m['items']) for m in variant)} |",
        f"| 头条 | {_headline(base)} | {_headline(variant)} |",
        "",
        "## 模块差异",
        "",
    ]
    for diff in module_diffs:
        lines.append(
            f"### {diff['module_id']} "
            f"(base {diff['base_count']} -> variant {diff['variant_count']})"
        )
        if diff["added"]:
            lines.append("- 仅 variant:")
            for story_id, title in diff["added"]:
                lines.append(f"  - {title} (`{story_id[:8]}`)")
        if diff["removed"]:
            lines.append("- 仅 base:")
            for story_id, title in diff["removed"]:
                lines.append(f"  - {title} (`{story_id[:8]}`)")
        if diff["reordered"]:
            lines.append("- 顺序变化:")
            for story_id, title, base_pos, variant_pos in diff["reordered"]:
                lines.append(
                    f"  - {title}: base #{base_pos} -> variant #{variant_pos} (`{story_id[:8]}`)"
                )
        if not (diff["added"] or diff["removed"] or diff["reordered"]):
            lines.append("- 无差异")
        lines.append("")

    lines += [
        "## 人工裁决",
        "",
        "- [ ] base 更好",
        "- [ ] variant 更好",
        "- [ ] 平局 / 需要调整",
        "- 理由: ",
        "",
        "> 裁决命令: `club-news experiment decide --experiment "
        f"{experiment.id} --winner base|variant --operator <你> [--write-back]`",
        "",
    ]
    return "\n".join(lines)


def write_comparison_report(session: Session, *, experiment_id: str, outputs_root: Path) -> Path:
    """把对比报告写入 outputs/<date>/<club>/experiments/<id>/comparison.md。"""
    experiment = session.get(ExperimentRunRecord, experiment_id)
    if experiment is None:
        raise ValueError(f"experiment not found: {experiment_id}")
    out_dir = (
        outputs_root / experiment.business_date / experiment.club_id / "experiments" / experiment.id
    )
    out_dir.mkdir(parents=True, exist_ok=True)
    path = out_dir / "comparison.md"
    path.write_text(build_comparison_report(session, experiment_id=experiment_id), encoding="utf-8")
    return path


def _edition_spec(session: Session, edition_id: str) -> list[dict[str, Any]]:
    """从 DB 读取 Edition 的模块与条目结构, 供对比使用。"""
    modules: list[dict[str, object]] = []
    module_rows = list(
        session.scalars(
            select(EditionModuleRecord)
            .where(EditionModuleRecord.edition_id == edition_id)
            .order_by(EditionModuleRecord.position)
        )
    )
    for module in module_rows:
        items = list(
            session.scalars(
                select(EditionItemRecord)
                .where(EditionItemRecord.edition_module_id == module.id)
                .order_by(EditionItemRecord.position)
            )
        )
        modules.append(
            {
                "module_id": module.module_id,
                "items": [
                    {
                        "story_id": item.story_id or "",
                        "title": item.title,
                        "position": item.position,
                        "content_priority": item.content_priority,
                        "certainty_label": item.certainty_label,
                    }
                    for item in items
                ],
            }
        )
    return modules


def _diff_modules(
    base: list[dict[str, Any]], variant: list[dict[str, Any]]
) -> list[dict[str, Any]]:
    """按模块对比 base/variant: added/removed/reordered 三类变化。"""
    base_by_module = {m["module_id"]: m for m in base}
    variant_by_module = {m["module_id"]: m for m in variant}
    module_ids: list[str] = []
    seen: set[str] = set()
    for module_id in [*base_by_module, *variant_by_module]:
        if module_id not in seen:
            seen.add(module_id)
            module_ids.append(module_id)

    diffs: list[dict[str, object]] = []
    for module_id in module_ids:
        base_items = base_by_module.get(module_id, {}).get("items", [])
        variant_items = variant_by_module.get(module_id, {}).get("items", [])
        base_pos = {item["story_id"]: item["position"] for item in base_items}
        variant_pos = {item["story_id"]: item["position"] for item in variant_items}
        base_titles = {item["story_id"]: item["title"] for item in base_items}
        variant_titles = {item["story_id"]: item["title"] for item in variant_items}
        added = [
            (item["story_id"], item["title"])
            for item in variant_items
            if item["story_id"] not in base_pos
        ]
        removed = [
            (item["story_id"], item["title"])
            for item in base_items
            if item["story_id"] not in variant_pos
        ]
        reordered = [
            (
                story_id,
                base_titles.get(story_id, variant_titles.get(story_id, "")),
                base_pos[story_id],
                variant_pos[story_id],
            )
            for story_id in base_pos
            if story_id in variant_pos and base_pos[story_id] != variant_pos[story_id]
        ]
        diffs.append(
            {
                "module_id": module_id,
                "base_count": len(base_items),
                "variant_count": len(variant_items),
                "added": added,
                "removed": removed,
                "reordered": reordered,
            }
        )
    return diffs


def _headline(spec: list[dict[str, Any]]) -> str:
    for module in spec:
        if module["module_id"] == "headline":
            items = module.get("items", [])
            if items:
                return str(items[0]["title"])
    return "-"
