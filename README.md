# Inter News

配置驱动、事实可追溯的足球俱乐部新闻生产流水线；首个样板俱乐部为国际米兰。

> 当前状态：`V0 / Project Bootstrap`。仓库只包含工程骨架、配置草案、质量门禁和设计文档，不包含真实新闻采集、数据库业务表、LLM 调用、日报生成或自动发布。

## 核心原则

- 俱乐部、信源、记者、评分、Prompt 和输出语言配置化。
- 新闻发布者、原始来源、事实与最终文章解耦。
- `Duplicate`（同一篇内容）与 `Same Story`（同一现实事件）严格分离。
- AI 不是爬虫、数据库、事实源或调度器；AI 输出必须结构化并受事实账本约束。
- 所有可发布结论必须能回溯至来源 URL；转载不得重复计为独立来源。
- 先以 7～14 天影子运行验证质量，再讨论自动发布和多俱乐部扩展。

## 本次初始化包含

- Python 3.12/3.13、`src` layout、Typer CLI 外壳；
- `uv` 锁定依赖，Ruff、mypy、pytest、pre-commit；
- GitHub Actions CI 与 Dependabot；
- 配置草案、包边界、运行目录和 Prompt 治理约定；
- 需求审核、架构、ADR、迭代路线与 onboarding 文档。

本次明确不包含：配置加载、SQLite 表、Source Adapter、网页抓取、去重、聚类、事实抽取、评分、日报、图片和调度业务实现。

## 快速开始

前置条件：Python 3.12 或 3.13，推荐安装 `uv`。

```powershell
uv sync --dev
uv run club-news --help
uv run club-news --version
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
config/             配置草案；当前 schema_version=0，候选信源默认关闭
prompts/            Prompt 治理说明；当前无业务 Prompt
src/club_news/      应用包与模块边界；当前仅有最小 CLI 外壳
tests/              smoke test；后续按阶段加入单元/契约/集成测试
data/               本地运行数据，不入 Git
outputs/            生成产物，不入 Git
docs/               审核、架构、ADR、onboarding 与运行文档
```

## 文档阅读顺序

1. [需求与 MVP 文档审核](docs/requirements-review.md)
2. [系统架构](docs/architecture.md)
3. [阶段性迭代计划](ROADMAP.md)
4. [架构决策记录](docs/adr/README.md)
5. [新成员手册](docs/onboarding/00-overview.md)

原始设计输入保留在 [国际米兰每日新闻自动生产系统 MVP 技术设计.md](国际米兰每日新闻自动生产系统%20MVP%20技术设计.md)，作为历史依据而不是未经评审的实现规范。

## 版本策略

- `0.0.x`：工程初始化和设计基线；
- `0.1.x`：基础能力与可重复采集；
- `0.2.x`：去重、来源追踪、Story 和 Fact；
- `0.3.x`：日报、卡片、调度与影子运行；
- `1.0.0`：质量门槛达标且具备可运维的 MVP。
