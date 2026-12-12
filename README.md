# Inter News

2026-12-12 项目范围调整，赛前分析模块停止开发，比赛数据分析将另建系统。旧研究与试稿保留为历史资料，详见[项目进展](docs/project-status.md)。

公众号支持按冻结原文自动审稿、修订后上传，翻译、主审稿和备用审稿可在「配置中心 → 模型 API」分别配置。上传断连会对账，回读标题、摘要、正文及图片一致后才显示送达；有限次数自动补推依赖 Web Worker 常驻。详见[审稿与模型配置](docs/adr/0026-wechat-draft-review.md)和[投递恢复](docs/adr/0027-wechat-delivery-recovery.md)。

配置驱动、事实可追溯的足球俱乐部新闻生产流水线；首个样板俱乐部为国际米兰。

当前启用 Inter Official、FCInterNews 和 Football Italia（国米 RSS）三个信源。Football Italia 于 2026-12-12 按用户非商用、注明来源的明确指令接入，支持 Feed 内正文与作者，技术验证和使用边界见[信源档案](docs/dossiers/football_italia.md)。

> 当前状态：`0.11.0 / Phase 1～16 + 本地 Web 管理控制台已实现`。原有 44 个 CLI 叶子能力和 14 节点流水线均已映射到控制台，并新增微信公众号草稿箱接入（`club-news wechat preview|push|list|get|delete|publish`，流水线自动推草稿、正式发布仅人工触发）与编辑策略校准（`club-news calibrate collect|propose`，LLM 提案、不自动改权重）；Phase 10 的 7～14 天影子运行（人工评测与观察）仍待执行，达标后才能进入 MVP 1.0；Phase 17 其余多渠道能力仍为规划。2026-10-03 已修复草稿防重复创建、dry-run 输出隔离及人工发布状态/恢复；真实账号联调与剩余执行任务见 [项目进展](docs/project-status.md)。

> 文档入口：全部相关文档见 [docs/INDEX.md](docs/INDEX.md)。

> 分支与运行基线：日常运行使用 `main`，功能、修复、文档和实验使用 `codex/` 下的短期分支。2026-12-08 已将现有开发结果合入本地 main；操作步骤与旧分支用途见[分支管理说明](docs/operations/branch-workflow.md)。

> 采集到公众号草稿的处理环节、已确认规则及人工复核边界：[新闻采编到公众号草稿指南](docs/onboarding/09-system-operation-and-adjustment-guide.md)；[CodeGraph 核心调用图谱](docs/codegraph/README.md)（2026-10-04 已生成本地索引）。公众号以 v2 Demo 为视觉基准，当前使用 v4，完整差异和复核项见 [样式全量对比](docs/wechat-style-comparison.md)。手机视觉验收仍待完成。

## 核心原则

2026-10-10 用户确认优先完善编辑工作台。当前网页已增加当日排序贡献、强规则、人工动作与恢复自动、重算和固定输入生成调整版；整体目标、分组采集与球迷刊物风格方案见 [编辑工作台产品计划](docs/design/editorial-workbench-product-plan.md)，操作步骤见 [Web 使用说明](docs/web-console.md)。分组采集、社交账号与网页配置编辑仍为规划；事件选稿和评论署名规则已按 [ADR-0025](docs/adr/0025-event-coverage-and-byline.md) 实现，策略在可选的 `config/coverage.yaml`，已推旧稿保留。

- 俱乐部、信源、记者、评分、Prompt 和输出语言配置化。
- 新闻发布者、原始来源、事实与最终文章解耦。
- `Duplicate`（同一篇内容）与 `Same Story`（同一现实事件）严格分离。
- AI 不是爬虫、数据库、事实源或调度器；AI 输出必须结构化并受事实账本约束。
- 所有可发布结论必须能回溯至来源 URL；转载不得重复计为独立来源。
- 先以 7～14 天影子运行验证质量，再讨论自动发布和多俱乐部扩展。
- 内容选择（Profile）、写作 Prompt、视觉模板和发布渠道解耦；同一 Edition 可多模板确定性渲染，模板不得携带事实。

## 当前已完成

- 采集：Inter Official + FCInterNews（RSS/网页适配器、安全 HTTP 基座）；
- 规范化与精确去重候选（版本化规则、body hash、`dedup_candidates`）；
- 来源追踪：`provenance_edges`（publisher/origin/reporter，未知不猜）；
- Story：`stories` + `story_members` 聚类与生命周期（new/active/official/stale）；
- Fact：`facts` + `fact_evidence` + 冲突组，Mock/Codex Provider 边界；
- 评分：`story_decisions`（Confidence/Importance/发布层级/来源限定）；
- 日报：`daily_reports` + Markdown/HTML/JSON/卡片渲染；
- 编排：`run` 全流水线（含 classify/context/rank）、`job_locks`、`--resume-from`、执行报告；中文编辑失败单篇归因不中断；
- 评测：`evaluate` / `quality`、Gold Set 模板与运行手册。
- 中文润色：`config/ai.yaml` 多后端（Mock / Codex / DeepSeek/Kimi），系统 Prompt 注册于 `config/prompts.yaml`。
- 日报与控制台增强：`run`/`report` 支持 `--since-hours` 时间窗，日报只含窗口内采集的新闻并按原文发布时间倒序；控制台 Story 列表默认只显示可发布（支持全部/可发布/已翻译/未发布过滤）并按原文时间倒序；信源卡片支持单源试采集（不落库）与健康快照生成。
- Phase 11：`compose`/`render` 与 EditionSpec；`input_snapshots` 固定输入快照，支持 `--as-of/--input-run` 历史重放；Artifact DAG 与保留清理；同日多 Profile 并列。
- Phase 12：`config/editorial.yaml` 注册 Profile（`daily-default`、`transfer-radar`）与模板（`daily-clean`、`inter-navy`）；`compose`/`render` 严格分离；渲染清单 `manifest.json`；官方来源判定改用 Source `authority` 角色。
- Phase 13：Story 分类（`classification.yaml`）、可叠加 Editorial Context（`contexts.yaml`）与可解释排序（`ranking.yaml`）；`classify/context/rank/review` 命令；`compose` 按内容模块编排，空模块不输出，头条守卫禁止低可信传闻进入事实型头条；人工置顶/降权/隐藏/改模块可审计。
- Phase 14：Transfer Case/Claim 账本（`transfers.yaml`、迁移 0015）；`transfer/transfer-outcome` 命令；转载按 origin 合并；`aborted_external` 不误罚来源；概率快照追加写可回放，官宣终态不再输出区间。
- Phase 15：信源发现与可靠度（迁移 0016、`reliability.yaml`）；`discovery scan|list|add|approve`、`health`、`reliability` 命令；候选必须 Dossier 审批、绝不自动启用；可靠度 Beta 更新展示样本量/区间。
- Phase 16：比赛/国脚结构化数据（迁移 0017、`match.yaml`）；`match add-fixture|add-lineup|add-callup|add-squad|list`；Context 由赛程与征召自动驱动。
- Phase 17 切片（公众号草稿箱）：`config/wechat.yaml`、迁移 `0020` `publication_records`；`club-news wechat preview|push|list|get|delete` 把 Edition 按梅阿查模板确定性渲染后推送草稿，并记录发布审计。

## 当前已知限制

2026-10-30已修复采集与草稿内容不一致：本次输入绑定、保守聚类、媒体限定评分、综合版全栏目及逐条覆盖审计，见[ADR-0021](docs/adr/0021-content-selection-consistency.md)。

- 完整 `run` 已传播 all-failed（Job `FAILED`、终止）和 partial（`PARTIAL_SUCCESS`、保留失败原因并继续审稿和上传成功采集稿件）；续跑已绑定原采集健康度和确切Edition；required Source仍待收口。
- `run --dry-run` 回滚数据库，产物隔离到 `outputs/dry-run/<run-id>/` 并跳过全部微信请求；仍会调用采集 HTTP 与配置的编辑模型。纯本地公众号预览使用 `wechat preview`。
- `report` 为兼容入口：旧 `daily_reports` 继续可读，同时产出默认 Edition 与模板渲染；`cards` 尚无独立 CLI，`report` 与 `cards` 阶段仍会重复渲染卡片。
- Phase 13 的排序权重是待校准初值，需影子运行标注集批准后才作为正式编辑策略；Phase 14 的 Claim 抽取以确定性规则为主（英文优先、意语部分支持），LLM 辅助抽取待迭代；Phase 15 可靠度需积累 Claim Outcome 样本后才产生输出；Phase 16 的赛程/征召数据当前靠确定性录入、尚未接第三方 Provider；Phase 17 多渠道生产仍为规划。

## 快速开始

前置条件：Python 3.12 或 3.13，推荐安装 `uv`。

```powershell
uv sync --dev
Set-Location web
npm install
npm run build
Set-Location ..
uv run club-news web
uv run club-news run --club inter --date $(Get-Date -Format yyyy-MM-dd)
uv run club-news edit --club inter
uv run club-news compose --club inter --date <date> --profile daily-default
uv run club-news render <edition-id> --format html --template inter-navy
uv run club-news evaluate --club inter --date <date> --gold <gold.json>
uv run club-news quality --club inter
uv run club-news locks
uv run pytest
```

Windows 启动 WebUI：双击根目录 [start-webui.cmd](start-webui.cmd)，自动准备依赖、构建页面并打开 `http://127.0.0.1:8765`。需要 uv 与 Node.js 20.19+；保留启动窗口，按 `Ctrl+C` 停止。指定端口、跳过构建等参数见 [Web 使用说明](docs/web-console.md#安装与启动)。

## 蓝黑往事

独立历史专题入口为 `uv run python -m club_news.history --help`。详见[生产与审核手册](docs/stories/README.md)。不参与新闻定时运行或微信投递。

## 常用命令

| 命令 | 说明 |
| --- | --- |
| `club-news config validate/show` | 校验 / 脱敏展示配置 |
| `club-news web [--no-open]` | 启动仅回环访问的本地管理控制台；需先构建 `web/dist` |
| `club-news db upgrade/status` | Alembic 迁移与状态 |
| `club-news source list/test <id>` | 信源列表 / 单源试采集（不落库） |
| `club-news collect --club inter --since-hours N` | 采集并落库 |
| `club-news normalize / dedupe` | 规范化 / 精确去重候选 |
| `club-news provenance / stories / facts / score` | 来源追踪 / Story / Fact / 评分 |
| `club-news edit --club inter` | 单独重做选中 Story 的中文编辑 |
| `club-news compose --club inter --date ... [--as-of ...] [--input-run ...]` | 从输入快照生成 EditionSpec（可历史重放） |
| `club-news render <edition-id> --format md/html --template ...` | 用指定模板确定性渲染 Edition |
| `club-news snapshots --club inter --date ...` | 列出可用输入快照 |
| `club-news classify --club inter` | Story 分类（类别/球队范围/主题） |
| `club-news context --club inter --date ... [--override ...]` | 计算/人工覆盖 Editorial Context |
| `club-news rank --club inter --date ...` | 分类→Context→可解释排序 |
| `club-news review --club inter --date ... [--action ...]` | 记录/列出人工编辑动作 |
| `club-news transfer --club inter --date ... [--list]` | 抽取转会 Claim 并生成概率快照 |
| `club-news transfer-outcome --claim ... --outcome ... --operator ...` | 记录 Claim 人工核验结果 |
| `club-news discovery scan/list/add/approve` | 信源候选发现与 Dossier 审批（不自动启用） |
| `club-news health --club inter` | 抓取健康度快照 |
| `club-news reliability --club inter` | 可靠度快照（样本/区间/漂移） |
| `club-news match add-fixture/add-lineup/add-callup/add-squad/list` | 赛程/名单/征召结构化数据 |
| `club-news experiment run/list/decide/report [--write-back]` | A/B 权重实验、对比报告与胜者写回（自我进化） |
| `club-news wechat preview <edition-id>` | 渲染 Edition 为公众号草稿 HTML（不请求微信） |
| `club-news wechat push <edition-id>` | 推送公众号草稿箱（只进草稿箱、不自动发布） |
| `club-news wechat review <edition-id>` | 运行大模型定稿审稿，保存问题和原文依据 |
| `club-news wechat list/get/delete` | 查看/删除公众号草稿 |
| `club-news wechat publish <edition-id>` | 人工正式图文发布（默认 draft 闸门拒绝；状态/恢复已修，真实正式发布待验收；不等同于订阅者消息群发） |
| `club-news calibrate collect [--club inter]` | 采集人工纠偏信号与待观察名宿/媒体言论（确定性） |
| `club-news calibrate propose [--signals <json>]` | LLM 生成调整提案（确定性校验，不自动改配置） |
| `club-news report --date YYYY-MM-DD [--since-hours N]` | 兼容入口：旧日报 + 默认 Edition 渲染（时间窗过滤） |
| `club-news run --club inter --date YYYY-MM-DD [--since-hours N]` | 完整流水线（含锁与执行报告，采集/日报时间窗） |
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
| `WECHAT_APP_ID` | 无 | 微信公众号 AppID（`provider` 之外独立读取） |
| `WECHAT_APP_SECRET` | 无 | 微信公众号 AppSecret |

密钥只从环境变量读取，不写入 YAML；`config show` 会自动脱敏。

## 仓库地图

```text
config/             配置；app/clubs/sources/reporters/scoring/normalization/clustering/quality/prompts/ai/editorial/classification/contexts/ranking/transfers/reliability/match/wechat
src/club_news/      config/storage/sources/extraction/ai/pipeline/render/jobs/web/CLI
web/                React + TypeScript + Vite 管理控制台源码（dist 不入 Git）
tests/              离线测试套件；默认不访问真实网络
data/               本地 SQLite 与运行数据，不入 Git
outputs/            生成产物与执行报告，不入 Git
docs/               审核、架构、ADR、onboarding、运行手册与评测模板
migrations/         Alembic 迁移（0001～0020）
```

## 文档

1. [需求与 MVP 文档审核](docs/requirements-review.md)
2. [系统架构](docs/architecture.md)
3. [阶段性迭代计划](ROADMAP.md)
4. [模块化、情境化、多渠道平台详细设计](docs/design/modular-editorial-platform.md)
5. [产品演进总览](docs/EVOLUTION_PLAN.md)
6. [架构决策记录](docs/adr/README.md)
7. [运行手册](docs/operations/runbook.md)
8. [采集进度说明](docs/collection-progress.md)
9. [新成员手册](docs/onboarding/00-overview.md)
10. [变更日志](docs/CHANGELOG.md)
11. [AI 后端配置](docs/ai-providers.md)
12. [系统参数与自我进化机制](docs/system-parameters.md)
13. [本地 Web 管理控制台使用与接口说明](docs/web-console.md)
14. [UI 管理控制台整改方案](docs/design/ui-management-console-remediation-plan.md)
15. [项目当前进展与下一阶段演进](docs/project-status.md)

## 版本策略

- `0.1.x`：基础平台与可重复采集（Phase 1/2）；
- `0.2.x`：去重、来源追踪、Story 和 Fact（Phase 3～6）；
- `0.3.x`：日报、卡片、调度与影子运行（Phase 7～10）；
- `0.4.x`：可重放 EditionSpec 与 Profile/Prompt/模板注册表（Phase 11/12）；
- `0.5.x`：Story 分类、Editorial Context 与可解释排序（Phase 13）；
- `0.6.x`：Transfer Case/Claim 账本与概率快照（Phase 14）；
- `0.7.x`：run 接入分类/排序、edit 重试与归因、Profile 模块差异化；
- `0.8.x`：信源发现与可靠度反馈（Phase 15）；
- `0.9.x`：比赛/国脚结构化数据与赛程驱动 Context（Phase 16）；
- `0.10.x`：A/B 权重实验与胜者写回（自我进化）；
- `0.11.x`：本地 Web 管理控制台、持久化操作队列与审计；
- `1.0.0`：质量门槛达标且具备可运维的 MVP。
- `1.x`：按 Phase 17 引入多渠道生产；不默认一次全部实施。
