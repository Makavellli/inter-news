# 存储与契约

## 当前状态

### 已确认

- 迁移版本：`0010`。
- 运行与采集表：`job_runs`、`stage_runs`、`source_runs`、`news_items`、`retrieved_artifacts`、`job_locks`。
- 语义表：`provenance_edges`、`stories`、`story_members`、`facts`、`fact_evidence`、`story_decisions`、`daily_reports`。
- 质量表：`quality_evaluations`。
- 去重候选表：`dedup_candidates`（只标记不合并）。
- 时间列统一 UTC；SQLite 通过 `UTCDateTime` 保持时区语义。

## 契约演进原则

- 配置、数据库、Prompt 和 DailyReport 分别版本化；数据库通过 Alembic 迁移演进。
- 规范化/聚类/评分规则均以 `rules_version` 版本化，重复执行幂等。
- 每个 Job 保存配置 hash；执行报告写入 `outputs/<date>/inter/execution-report.json`。

## 待确认

- Story 聚类阈值与评分权重需人工 Gold Set 校准。
- `CodexProvider` 需在真实环境验证后替换 MockProvider。
