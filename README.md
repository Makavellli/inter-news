# Inter News

配置驱动、事实可追溯的足球俱乐部新闻生产流水线；首个样板俱乐部为国际米兰。

> 当前状态：`0.2.0 / Phase 3 Normalize + Dedupe`。已完成真实采集（Inter Official + FCInterNews）、版本化规范化与精确去重候选。尚未包含 Story 聚类、来源追踪、事实抽取、AI 写稿、日报与自动发布。

## 核心原则

- 俱乐部、信源、记者、评分、Prompt 和输出语言配置化。
- 新闻发布者、原始来源、事实与最终文章解耦。
- `Duplicate`（同一篇内容）与 `Same Story`（同一现实事件）严格分离。
- AI 不是爬虫、数据库、事实源或调度器；AI 输出必须结构化并受事实账本约束。
- 所有可发布结论必须能回溯至来源 URL；转载不得重复计为独立来源。
- 先以 7～14 天影子运行验证质量，再讨论自动发布和多俱乐部扩展。

## 当前已完成

- Python 3.12/3.13、Typer CLI、uv、Ruff、mypy、pytest、pre-commit、GitHub Actions CI；
- 类型化配置（`schema_version: 1`）与脱敏输出；
- SQLite + Alembic（0001 运行表 / 0002 新闻与证据 / 0003 规范化与去重候选）；
- 安全 HTTP 基座与 Source Adapter SPI；RSS、Inter Official、FCInterNews 适配器；
- `collect`、`source list/test`、`normalize`、`dedupe` CLI；
- 版本化规范化（URL/Unicode/空白）与 `body_hash`；
- 精确去重候选表 `dedup_candidates`（只标记不合并）；
- Source Dossier、ADR、路线图与 onboarding 文档。

当前明确不包含：Story 聚类、来源追踪、事实抽取、评分、日报、图片和调度，按 `ROADMAP.md` 后续阶段推进。

## 快速开始

前置条件：Python 3.12 或 3.13，推荐安装 `uv`。

```powershell
uv sync --dev
uv run club-news config validate
uv run club-news db upgrade
uv run club-news source list
uv run club-news source test fcinternews --since-hours 12
uv run club-news collect --club inter --since-hours 12
uv run club-news normalize --club inter
uv run club-news dedupe --club inter
uv run club-news db status
```

质量检查：

```powershell
uv run ruff check src tests
uv run ruff format --check src tests
uv run mypy
uv run pytest
```

## 仓库地图

```text
config/             配置；normalization.yaml 为版本化规范化规则
prompts/            Prompt 治理说明；当前无业务 Prompt
src/club_news/      config/storage/sources/pipeline/extraction/CLI
tests/              56 个离线测试；默认不访问真实网络
data/               本地 SQLite 与运行数据，不入 Git
outputs/            生成产物，不入 Git
docs/dossiers/      已启用信源的合规与技术验证档案
docs/               审核、架构、ADR、onboarding 与运行文档
migrations/         0001 运行表 / 0002 新闻与证据 / 0003 规范化与去重候选
```

## 文档阅读顺序

1. [需求与 MVP 文档审核](docs/requirements-review.md)
2. [系统架构](docs/architecture.md)
3. [阶段性迭代计划](ROADMAP.md)
4. [架构决策记录](docs/adr/README.md)
5. [新成员手册](docs/onboarding/00-overview.md)

原始设计输入保留在 [国际米兰每日新闻自动生产系统 MVP 技术设计.md](国际米兰每日新闻自动生产系统%20MVP%20技术设计.md)，作为历史依据而不是未经评审的实现规范。

## 版本策略

- `0.1.x`：基础平台与可重复采集（Phase 1/2）；
- `0.2.x`：去重、来源追踪、Story 和 Fact（Phase 3～6）；
- `0.3.x`：日报、卡片、调度与影子运行；
- `1.0.0`：质量门槛达标且具备可运维的 MVP。
