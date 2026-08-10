# 存储与契约

## 当前状态

### 已确认

- Phase 1 已通过 Alembic 创建运行状态表：`job_runs`、`stage_runs`、`source_runs` 与 `alembic_version`。
- `config/*.yaml` 为 `schema_version: 1`，由 `club-news config validate` 校验。
- 尚未创建新闻业务表：无 `news_items`、`stories`、`facts`、`reports`。
- SQLite 使用 WAL、busy timeout，时间列统一 UTC 且读写保持时区语义。

## 目标存储分工

- Git/YAML：静态业务配置与版本历史。
- SQLite：运行记录、文章、Story、Fact、Report 和证据关系。
- `outputs/`：面向人工检查/分发的结构化产物。

## 契约演进原则

- 配置、数据库、Prompt 和 DailyReport 分别版本化。
- 数据库通过迁移工具升级，不使用 `create_all()` 代替正式迁移。
- 枚举新增优先向后兼容；重命名需迁移。
- 每个 Job 保存配置 hash、代码版本、规则版本和 Prompt 版本。

## 待确认的 ERD

Phase 2 评审 `NewsItem` 与原始响应元数据；Phase 4～8 再增量加入 Provenance、Story、Fact 和 Report；不在当前阶段一次性创建所有表。
