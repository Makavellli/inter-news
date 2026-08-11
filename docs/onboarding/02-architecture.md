# 架构导读

## 核心视角

```mermaid
flowchart TD
  A["外部信源（不可信输入）"] --> B["采集与标准化"]
  B --> C["去重与出处关系"]
  C --> D["Story 生命周期"]
  D --> E["Fact + Evidence"]
  E --> F["评分与中文编辑"]
  F --> G["DailyReport JSON"]
  G --> H["Markdown / HTML / Card"]
```

### 已确认

- 采用模块化单体和适配器边界；证据：`docs/adr/0001-modular-monolith.md`。
- YAML 是静态配置唯一事实源；证据：`docs/adr/0002-config-source-of-truth.md`。
- AI 和调度均可替换；证据：`docs/adr/0003-ai-and-scheduling-boundaries.md`。
- SQLite 通过 Alembic 迁移演进；证据：`docs/adr/0004-sqlite-and-migrations.md`。
- 来源追踪、Story、Fact、评分、日报与流水线编排决策见 `docs/adr/0005..0011`。
- Phase 1～9 已实现；Phase 10 影子运行观察待执行。

## Phase 11+ 规划视角

```mermaid
flowchart TD
  A["Story / Fact / BaseDecision"] --> B["EditorialContext"]
  B --> C["ContentModule + Ranking"]
  C --> D["EditionSpec"]
  D --> E1["Markdown / HTML / WeChat"]
  D --> E2["Audio"]
  D --> E3["Video"]
```

规划的核心变化是增加 StageArtifact 固定输入，以 EditionSpec 分离“选择什么内容”和“如何呈现”。详细设计见 `docs/design/modular-editorial-platform.md`，Proposed 决策见 ADR-0012～0015。

### 关键依赖纪律

- `domain` 不依赖 Web/DB/CLI/LLM 框架。
- `render` 不能发明事实。
- `ai` 不抓网页、不直接写数据库。
- `sources` 不决定是否发布。
- `jobs` 负责编排，不包含站点解析细节。
- 未来 `render/production` 只能消费 EditionSpec，不得回查数据库补充未选事实。

完整说明见 `docs/architecture.md`。
