# Inter News

配置驱动、事实可追溯的足球俱乐部新闻生产流水线；首个样板俱乐部为国际米兰。

> 当前状态：`0.3.0 / Phases 4-10 implemented`。已完成来源追踪、Story、Fact、评分、日报、卡片与完整流水线编排；Phase 10 的 7～14 天影子运行（人工评测与观察）待执行，达标后进入 MVP 1.0。

## 核心原则

- 俱乐部、信源、记者、评分、Prompt 和输出语言配置化。
- 新闻发布者、原始来源、事实与最终文章解耦。
- `Duplicate`（同一篇内容）与 `Same Story`（同一现实事件）严格分离。
- AI 不是爬虫、数据库、事实源或调度器；AI 输出必须结构化并受事实账本约束。
- 所有可发布结论必须能回溯至来源 URL；转载不得重复计为独立来源。
- 先以 7～14 天影子运行验证质量，再讨论自动发布和多俱乐部扩展。

## 当前已完成

- 采集：Inter Official + FCInterNews（RSS/网页适配器、安全 HTTP 基座）；
- 规范化与精确去重候选（版本化规则、body hash、`dedup_candidates`）；
- 来源追踪：`provenance_edges`（publisher/origin/reporter，未知不猜）；
- Story：`stories` + `story_members` 聚类与生命周期（new/active/official/stale）；
- Fact：`facts` + `fact_evidence` + 冲突组，Mock/Codex Provider 边界；
- 评分：`story_decisions`（Confidence/Importance/发布层级/来源限定）；
- 日报：`daily_reports` + Markdown/HTML/JSON/卡片渲染；
- 编排：`run` 全流水线、`job_locks`、`--resume-from`、执行报告；
- 评测：`evaluate` / `quality`、Gold Set 模板与运行手册。

## 快速开始

```powershell
uv sync --dev
uv run club-news run --club inter --date $(Get-Date -Format yyyy-MM-dd)
uv run club-news evaluate --club inter --date <date> --gold <gold.json>
uv run club-news quality --club inter
uv run club-news locks
uv run pytest
```

## 文档

1. [需求与 MVP 文档审核](docs/requirements-review.md)
2. [系统架构](docs/architecture.md)
3. [阶段性迭代计划](ROADMAP.md)
4. [架构决策记录](docs/adr/README.md)
5. [运行手册](docs/operations/runbook.md)
6. [新成员手册](docs/onboarding/00-overview.md)

## 版本策略

- `0.1.x`：基础平台与可重复采集（Phase 1/2）；
- `0.2.x`：去重、来源追踪、Story 和 Fact（Phase 3～6）；
- `0.3.x`：日报、卡片、调度与影子运行（Phase 7～10）；
- `1.0.0`：质量门槛达标且具备可运维的 MVP。
