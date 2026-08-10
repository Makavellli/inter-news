# 架构决策记录（ADR）

| ADR | 状态 | 决策 |
| --- | --- | --- |
| [0001](0001-modular-monolith.md) | Accepted | 模块化单体与端口/适配器边界 |
| [0002](0002-config-source-of-truth.md) | Accepted | YAML 是静态配置唯一事实源 |
| [0003](0003-ai-and-scheduling-boundaries.md) | Accepted | AI Provider 与调度器均为可替换外部适配器 |
| [0004](0004-sqlite-and-migrations.md) | Accepted | SQLite + Alembic 作为运行存储 |
| [0005](0005-source-adapters-and-http-safety.md) | Accepted | Source Adapter SPI 与安全 HTTP 基座 |
| [0006](0006-normalization-and-dedup-candidates.md) | Accepted | 版本化规范化与精确去重候选 |
| [0007](0007-provenance.md) | Accepted | 来源追踪（Publisher/Origin/Reporter） |
| [0008](0008-story-clustering.md) | Accepted | Story 聚类与生命周期 |
| [0009](0009-fact-ledger.md) | Accepted | Fact Ledger 与 AI Provider 边界 |
| [0010](0010-scoring-policy.md) | Accepted | Confidence/Importance 评分与编辑策略 |
| [0011](0011-reports-and-orchestration.md) | Accepted | 日报、渲染与流水线编排 |
