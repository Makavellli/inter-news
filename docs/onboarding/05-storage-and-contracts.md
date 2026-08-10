# 存储与契约

## 当前状态

### 已确认

- 当前没有数据库和业务表；`data/` 只有占位文件且运行内容不入 Git。
- `config/*.yaml` 是 `schema_version: 0` 草案，尚未由程序加载。

## 目标存储分工

- Git/YAML：静态业务配置与版本历史。
- SQLite：运行记录、文章、Story、Fact、Report 和证据关系。
- `outputs/`：面向人工检查/分发的结构化产物。

## 契约演进原则

- 配置、数据库、Prompt 和 DailyReport 分别版本化。
- 数据库通过迁移工具升级。
- 枚举新增优先向后兼容；重命名需迁移。
- 每个 Job 保存配置 hash、代码版本、规则版本和 Prompt 版本。

## 待确认的 ERD

Phase 1/2 评审 `JobRun/StageRun/SourceRun/NewsItem`，Phase 4～8 再增量加入 Provenance、Story、Fact 和 Report；不在初始化阶段一次性创建所有表。
