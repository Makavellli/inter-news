# ADR-0003：AI 与调度均为外部适配器

- 状态：Accepted
- 日期：2026-08-10

## 背景

原设计偏向 Codex Scheduled tasks 与 `codex exec`。二者适合快速验证，但产品核心若直接依赖桌面在线状态、CLI 输出或特定模型，将难以测试和迁移。

## 决策

- 业务入口是确定性、幂等的普通 CLI；Scheduled tasks、cron、CI 等只负责触发。
- LLM 能力通过 AI Provider 端口使用；Codex CLI、OpenAI API 和 Mock 都是适配器。
- Codex CLI 适配器使用输出 Schema 约束最终结果；JSONL 只用于运行事件与观测。

## 后果

- 优点：可离线测试、可替换 Provider、不会把桌面调度限制传播到领域模型。
- 代价：需要额外定义结构化契约、错误分类和 Provider 能力差异。
