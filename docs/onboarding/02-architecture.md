# 架构导读

## 核心视角

```mermaid
flowchart TD
  A["外部信源（不可信输入）"] --> B["采集与标准化"]
  B --> C["去重与出处关系"]
  C --> D["Story 生命周期"]
  D --> E["Fact + Evidence"]
  E --> F["评分与编辑选择"]
  F --> G["DailyReport JSON"]
  G --> H["Markdown / HTML / Card"]
```

### 已确认

- 采用模块化单体和适配器边界；证据：`docs/adr/0001-modular-monolith.md`。
- YAML 是静态配置唯一事实源；证据：`docs/adr/0002-config-source-of-truth.md`。
- AI 和调度均可替换；证据：`docs/adr/0003-ai-and-scheduling-boundaries.md`。
- SQLite 通过 Alembic 迁移演进；证据：`docs/adr/0004-sqlite-and-migrations.md`。
- Phase 1 已实现配置、运行状态存储与结构化日志。

### 关键依赖纪律

- `domain` 不依赖 Web/DB/CLI/LLM 框架。
- `render` 不能发明事实。
- `ai` 不抓网页、不直接写数据库。
- `sources` 不决定是否发布。
- `jobs` 负责编排，不包含站点解析细节。

完整说明见 `docs/architecture.md`。
