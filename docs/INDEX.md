# Inter News 项目文档索引

- 适用版本：`0.11.0`（Alembic `0020`）
- 更新日期：2026-12-12
- 一句话：本文是仓库全部相关文档的入口；按读者与用途分组，先看「快速入门」再按需深入。

> 文档状态约定：`已实现` 表示当前代码支持；`规划/Proposed` 表示设计候选，不代表功能已存在。文档自身标注为准。

## 0. 快速入门（新人先读）

| 文档 | 说明 |
| --- | --- |
| [README.md](../README.md) | 项目定位、当前状态、快速开始与常用命令 |
| [AGENTS.md](../AGENTS.md) | 项目约定、开发边界、工程规范与提交前验证（协作 Agent 的项目指令） |
| [00-overview.md](onboarding/00-overview.md) | 项目总览与一句话说明 |
| [新闻采编到公众号草稿指南](onboarding/09-system-operation-and-adjustment-guide.md) | 14节点、主体与时间窗、事件归并/跨期去重、中文署名/时区、版本/图片/上传闸门及人工复核边界 |
| [CodeGraph 图谱](codegraph/README.md) | 本机索引、核心实际调用关系、完整 JSON 与查询方法 |
| [08-newcomer-first-week.md](onboarding/08-newcomer-first-week.md) | 新成员第一周阅读路线 |
| [requirements-review.md](requirements-review.md) | 需求与 MVP 技术设计审核结论（基线修订理由） |
| [ROADMAP.md](../ROADMAP.md) | 阶段迭代计划、交付物与退出条件 |
| [project-status.md](project-status.md) | 截至2026-12-08的实现状态、实际草稿验收、剩余任务与影子运行边界 |

## 1. 架构与设计

2026-10-29 新增赛前分析研究：[完整研究报告](design/prematch-analysis-research.md)、[分阶段上线方案](design/prematch-analysis-rollout.md)、[人工采编工作单](templates/prematch-editorial-brief.md)。研究与Proposed分期设计保留；2026-11-04已增加[独立本地试稿P0](adr/0024-prematch-local-pilot.md)，第三方数据Provider及后续自动接入尚未实现。

| 文档 | 说明 |
| --- | --- |
| [architecture.md](architecture.md) | 系统架构、14 节点主链路、数据流与实现边界 |
| [公众号栏目与首月选题](design/wechat-columns.md) | 蓝黑故事、高光时刻等栏目提案 · [16 个选题与原文](design/wechat-columns-sources.md) · [七份本地样刊](design/wechat-columns-preview.html) · [采编工作单](templates/wechat-column-brief.md) |
| [编辑工作台产品计划](design/editorial-workbench-product-plan.md) | 2026-10-10 用户目标、排序操作、采集分组/社交/球迷风格设计与分步验收 |
| [design/modular-editorial-platform.md](design/modular-editorial-platform.md) | 模块化、情境化足球新闻平台详细设计（Phase 11～17） |
| [design/ui-management-console-remediation-plan.md](design/ui-management-console-remediation-plan.md) | UI 管理控制台整改方案（已实现基线 + 规划增强） |
| [EVOLUTION_PLAN.md](EVOLUTION_PLAN.md) | 产品演进方向：从固定日报到模块化多渠道平台 |
| [system-parameters.md](system-parameters.md) | 系统参数、规则配置与自我进化机制说明 |
| [design/inter-news-mvp-technical-design.md](design/inter-news-mvp-technical-design.md) | 历史概念设计基线（已修订，不作为当前权威规格） |

## 2. 架构决策（ADR）

| 文档 | 说明 |
| --- | --- |
| [adr/README.md](adr/README.md) | ADR-0001～0027 索引（全部 Accepted） |

决策主题速查：模块化单体（0001）、YAML 配置唯一事实源（0002）、AI/调度外部适配器（0003）、SQLite + Alembic（0004）、Source SPI 与 HTTP 安全（0005）、规范化与去重候选（0006）、来源追踪（0007）、Story 聚类（0008）、Fact Ledger（0009）、评分策略（0010）、日报与编排（0011）、Artifact/EditionSpec（0012）、Context/排序（0013）、转会 Claim/可靠度（0014）、信源发现与审批（0015）、Profile/Prompt/模板注册表（0016）、本地管理控制台（0017）、微信公众号草稿箱对接（0018）、LLM 辅助编辑策略校准（0019）、公众号人工正式图文发布（0020）、输入/草稿一致性（0021）、主体范围/正文图集（0022）、不可变原文修订（0023）、赛前本地试稿（0024）、跨期事件选稿/评论署名（0025）、公众号定稿审稿/模型任务分配（0026）、草稿自动恢复/远端对账验收/备用审稿（0027）。

## 3. 功能与模块说明

| 文档 | 说明 |
| --- | --- |
| [web-console.md](web-console.md) | Web 管理控制台使用、页面能力与 API 速查（含「公众号草稿」页与 publications API） |
| [ai-providers.md](ai-providers.md) | 中文润色 AI Provider（mock/codex/openai_compat）配置 |
| [wechat-style-comparison.md](wechat-style-comparison.md) | v2 Demo 全页面同内容对照、v3 差异、v4 处理与手机验收项 |
| [collection-progress.md](collection-progress.md) | 采集进度功能设计：实时 progress.json + CLI/UI 查看 |
| [CHANGELOG.md](CHANGELOG.md) | 版本变更日志（含 Unreleased 待发布条目） |
| [../prompts/README.md](../prompts/README.md) | Prompt 目录治理说明（注册表 `config/prompts.yaml`） |
| [../config/README.md](../config/README.md) | 配置目录约定与评审基线说明 |

## 4. 信源合规（Source Dossier）

| 文档 | 说明 |
| --- | --- |
| [templates/source-dossier.md](templates/source-dossier.md) | Dossier 填写模板（ToS/robots/许可/抓取方式/验证日期） |
| [dossiers/fcinternews.md](dossiers/fcinternews.md) | FCInterNews 合规档案 |
| [dossiers/inter_official_news.md](dossiers/inter_official_news.md) | Inter Official Website 合规档案 |
| [dossiers/football_italia.md](dossiers/football_italia.md) | Football Italia 国米 RSS、技术验证与用户接入决定 |

## 5. 部署、运维与排障

| 文档 | 说明 |
| --- | --- |
| [operations/runbook.md](operations/runbook.md) | 每日影子运行手册、冒烟命令与故障排查（含公众号草稿箱自动推送与人工搬运 SOP） |
| [onboarding/06-deploy-ops.md](onboarding/06-deploy-ops.md) | 本地部署与运维说明 |
| [onboarding/07-debugging-faq.md](onboarding/07-debugging-faq.md) | 排障 FAQ（安装/运行/数据问题） |

## 6. 模板与协作流程

| 文档 | 说明 |
| --- | --- |
| [templates/daily-evaluation.md](templates/daily-evaluation.md) | 日报人工评测 / Gold Set 模板 |
| [../.github/pull_request_template.md](../.github/pull_request_template.md) | PR 模板（阶段一致性 + 验证清单） |
| [operations/branch-workflow.md](operations/branch-workflow.md) | main 运行基线、短期分支、旧分支用途和合入验证流程 |

## 7. 领域与数据（onboarding 系列）

| 文档 | 说明 |
| --- | --- |
| [onboarding/01-business-domain.md](onboarding/01-business-domain.md) | 业务领域、核心对象与关键约束 |
| [onboarding/02-architecture.md](onboarding/02-architecture.md) | 架构导读（外部信源不可信、分层与端口） |
| [onboarding/03-business-flows.md](onboarding/03-business-flows.md) | 业务流程（主流程、Edition 流程、人工动作） |
| [onboarding/04-data-flows.md](onboarding/04-data-flows.md) | 数据链路（阶段输入/输出/质量控制） |
| [onboarding/05-storage-and-contracts.md](onboarding/05-storage-and-contracts.md) | 存储与契约（迁移 0020、表清单） |

## 建议阅读顺序

- **5 分钟**：`README.md` → `onboarding/00-overview.md` → `project-status.md`。
- **30 分钟**：追加 `requirements-review.md`、`architecture.md`、`operations/runbook.md`。
- **深入某块**：ADR（决策理由）→ `design/`（平台设计）→ `web-console.md`（界面/API）→ `system-parameters.md`（参数与规则）。
- **接手运行**：`onboarding/08-newcomer-first-week.md` + `runbook.md` + 对应 Dossier。

## 维护约定

- 新增或重命名文档时，同步更新本索引。
- 文档中的「已实现 / 规划」以文档自身标注与 `ROADMAP.md` 阶段为准，索引不替代原文档。
- 本索引不复制正文内容，只做入口与一句话定位。
