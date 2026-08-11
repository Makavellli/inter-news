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
- 中文润色：`config/ai.yaml` 多后端（Mock / Codex / DeepSeek/Kimi）。

## 快速开始

前置条件：Python 3.12 或 3.13，推荐安装 `uv`。

```powershell
uv sync --dev
uv run club-news run --club inter --date $(Get-Date -Format yyyy-MM-dd)
uv run club-news edit --club inter
uv run club-news evaluate --club inter --date <date> --gold <gold.json>
uv run club-news quality --club inter
uv run club-news locks
uv run pytest
```

## 常用命令

| 命令 | 说明 |
| --- | --- |
| `club-news config validate/show` | 校验 / 脱敏展示配置 |
| `club-news db upgrade/status` | Alembic 迁移与状态 |
| `club-news source list/test <id>` | 信源列表 / 单源试采集（不落库） |
| `club-news collect --club inter --since-hours N` | 采集并落库 |
| `club-news normalize / dedupe` | 规范化 / 精确去重候选 |
| `club-news provenance / stories / facts / score` | 来源追踪 / Story / Fact / 评分 |
| `club-news report --date YYYY-MM-DD` | 生成并渲染日报 |
| `club-news run --club inter --date YYYY-MM-DD` | 完整流水线（含锁与执行报告） |
| `club-news evaluate --gold <json> --date ...` | 录入人工评测 |
| `club-news quality` | 查看最新质量指标与目标达成情况 |
| `club-news locks` | 查看活动锁 |

## 环境变量

| 变量 | 默认 | 说明 |
| --- | --- | --- |
| `CLUB_NEWS_ENV` | `development` | 运行环境标签 |
| `CLUB_NEWS_CONFIG_DIR` | `config` | 配置文件目录 |
| `CLUB_NEWS_DATA_DIR` | `app.yaml paths.data` | 数据目录 |
| `CLUB_NEWS_OUTPUT_DIR` | `app.yaml paths.outputs` | 输出目录 |
| `CLUB_NEWS_DATABASE_URL` | `sqlite:///data/club_news.db` | SQLite 连接串（覆盖路径） |

密钥只从环境变量读取，不写入 YAML；`config show` 会自动脱敏。

## 仓库地图

```text
config/             配置；app/clubs/sources/reporters/scoring/normalization/clustering/quality
prompts/            Prompt 治理说明；当前无业务 Prompt
src/club_news/      config/storage/sources/extraction/ai/pipeline/render/jobs/CLI
tests/              68 个离线测试；默认不访问真实网络
data/               本地 SQLite 与运行数据，不入 Git
outputs/            生成产物与执行报告，不入 Git
docs/               审核、架构、ADR、onboarding、运行手册与评测模板
migrations/         Alembic 迁移（0001～0010）
```

## 文档

1. [需求与 MVP 文档审核](docs/requirements-review.md)
2. [系统架构](docs/architecture.md)
3. [阶段性迭代计划](ROADMAP.md)
4. [公众号/视频演进计划](docs/EVOLUTION_PLAN.md)
5. [架构决策记录](docs/adr/README.md)
6. [运行手册](docs/operations/runbook.md)
7. [采集进度说明](docs/collection-progress.md)
8. [新成员手册](docs/onboarding/00-overview.md)
9. [变更日志](docs/CHANGELOG.md)
10. [AI 后端配置](docs/ai-providers.md)

## 版本策略

- `0.1.x`：基础平台与可重复采集（Phase 1/2）；
- `0.2.x`：去重、来源追踪、Story 和 Fact（Phase 3～6）；
- `0.3.x`：日报、卡片、调度与影子运行（Phase 7～10）；
- `1.0.0`：质量门槛达标且具备可运维的 MVP。
