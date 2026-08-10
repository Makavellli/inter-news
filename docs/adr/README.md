# 架构决策记录（ADR）

| ADR | 状态 | 决策 |
| --- | --- | --- |
| [0001](0001-modular-monolith.md) | Accepted | 模块化单体与端口/适配器边界 |
| [0002](0002-config-source-of-truth.md) | Accepted | YAML 是静态配置唯一事实源 |
| [0003](0003-ai-and-scheduling-boundaries.md) | Accepted | AI Provider 与调度器均为可替换外部适配器 |
| [0004](0004-sqlite-and-migrations.md) | Accepted | SQLite + Alembic 作为运行存储 |
| [0005](0005-source-adapters-and-http-safety.md) | Accepted | Source Adapter SPI 与安全 HTTP 基座 |
| [0006](0006-normalization-and-dedup-candidates.md) | Accepted | 版本化规范化与精确去重候选 |
