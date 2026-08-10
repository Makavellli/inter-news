# 存储与契约

## 当前状态

### 已确认

- 迁移版本：`0002`。
- 运行表：`job_runs`、`stage_runs`、`source_runs`、`alembic_version`。
- 采集表：`news_items`（`(source_id, external_id)` 幂等唯一）、`retrieved_artifacts`（响应证据 hash + 预览）。
- 尚无 Story、Fact、Report 等编辑/语义表。
- 时间列统一 UTC；SQLite 通过 `UTCDateTime` 保持时区语义。

## 目标存储分工

- Git/YAML：静态业务配置与版本历史。
- SQLite：运行记录、文章、证据、Story、Fact、Report 和关系。
- `outputs/`：面向人工检查/分发的结构化产物。

## 契约演进原则

- 配置、数据库、Prompt 和 DailyReport 分别版本化。
- 数据库通过 Alembic 迁移演进。
- 每个 Job 保存配置 hash、代码版本、规则版本和 Prompt 版本。
- `news_items.external_id` 缺失时由 `canonical_url` 哈希生成，保证幂等。

## 待确认的 ERD

Phase 3 增加规范化/去重字段；Phase 4～8 增量加入 Provenance、Story、Fact 和 Report。
