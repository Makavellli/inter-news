# 存储与契约

## 当前状态

### 已确认

- 迁移版本：`0003`。
- 运行表：`job_runs`、`stage_runs`、`source_runs`、`alembic_version`。
- 采集表：`news_items`（幂等唯一键 `(source_id, external_id)`）、`retrieved_artifacts`。
- 规范化列：`normalized_title`、`normalized_body`、`body_hash`、`url/time/text_normalization_version`。
- 去重候选表：`dedup_candidates`（`content_hash` / `canonical_url`，只标记不合并）。
- 尚无 Story、Fact、Report 等编辑/语义表。
- 时间列统一 UTC；SQLite 通过 `UTCDateTime` 保持时区语义。

## 目标存储分工

- Git/YAML：静态业务配置与版本历史。
- SQLite：运行记录、文章、证据、去重候选、Story、Fact、Report 和关系。
- `outputs/`：面向人工检查/分发的结构化产物。

## 契约演进原则

- 配置、数据库、Prompt 和 DailyReport 分别版本化。
- 数据库通过 Alembic 迁移演进。
- 规范化规则以 `config/normalization.yaml` 的 `rules_version` 版本化，重复执行幂等。
- `news_items.external_id` 缺失时由 `canonical_url` 哈希生成。

## 待确认的 ERD

Phase 4～8 增量加入 Provenance、Story、Fact 和 Report。
