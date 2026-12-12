# 产品演进总览：从固定日报到模块化多渠道新闻平台

2026-12-12 范围调整，独立赛前分析与比赛数据模型不再纳入本项目演进计划，另建系统。历史方案保留，既有比赛新闻采编继续维护。

- 状态：规划文档（Phase 11/12/13/14/15/16 已实现）
- 更新日期：2026-10-10
- 当前阶段：0.11.0 本地管理控制台已完成，用于辅助 Phase 10 影子运行观察；Phase 11～16 已实现，Phase 17 公众号切片已有代码，其余规划

## 1. 文档职责

本文回答“产品按什么方向演进”，不重复详细表结构和节点规格：

- 阶段顺序、任务和退出条件：`ROADMAP.md`。
- 功能、业务规则、表结构、配置和验收场景：`docs/design/modular-editorial-platform.md`。
- 当前已实现架构：`docs/architecture.md`。
- 关键决策：`docs/adr/README.md`。

本文中的 Phase 17 为规划，不表示已经实现；Phase 11/12/13/14/15/16 已按 ROADMAP 实现（EditionSpec、输入快照重放、Profile/Prompt/模板注册表、多模板渲染、Story 分类 + Editorial Context + 可解释排序、转会 Claim 账本与概率快照、信源候选发现 + 健康度/可靠度、比赛/国脚结构化数据与赛程驱动 Context）。

## 2. 总体方向

近期产品目标已细化为单俱乐部编辑工作台：Web 完成选来源、看候选、排序纠偏、中文编辑、版本预览和公众号草稿，CLI 保留同等业务入口。当前已实现排序解释和人工控制；按次采集分组、社交适配器、球迷刊物风格 Prompt 评测与配置写入仍待实施。用户已确认风格与本轮优先项，契约、顺序和验收见 [产品计划](design/editorial-workbench-product-plan.md)；可靠性 T3 和 Phase 10 观察继续保留。

```mermaid
flowchart LR
  A["0.11.0 内容流水线 + 本地管理控制台"] --> B["Phase 10 质量验收"]
  B --> C["可重放 EditionSpec"]
  C --> D["多 Profile / Prompt / Template"]
  D --> E["情境化模块与排序"]
  E --> F["转会情报与动态可靠度"]
  F --> G["比赛 / 国家队 / 社交证据"]
  G --> H["公众号 / 音频 / 视频"]
  H --> I["有限发布与规模化"]
```

演进原则是先稳定内容契约，再增加渠道。公众号、音频和视频不能各自重新选择事实和新闻顺序，而应共同消费同一份 EditionSpec。

## 3. 阶段摘要

### A. Phase 10：影子运行收尾（当前）

- 每日执行 `run`、人工评测 `evaluate`、查看 `quality`。
- 连续 7 天达到门槛，14 天无系统性回归。
- 补充记录 Context、期望模块、人工排序调整、转会 Claim/Outcome 和审核耗时。
- 当前可使用已实现的多模板、转会概率、自动发现和本地控制台辅助标注与观察；本阶段维护已落地的公众号草稿与人工发布切片，草稿可靠性和 API 联调已完成，继续手机异常排查、续跑输入绑定与长期验收；其余 Phase 17 扩展继续等待决策门。

### B. Phase 11～12：可重放内容版本与多模板（已实现，2026-08-11）

- 已实现输入快照、Artifact DAG 与幂等契约（迁移 0012/0013）：`compose --as-of/--input-run` 历史重放，`report` 为旧日报兼容入口。
- 已实现 EditionSpec，`daily-default` 与 `transfer-radar` 同日并存。
- 已实现 compose/render 分离与多模板渲染（`daily-clean`、`inter-navy`）。
- 已实现 Profile/Prompt/模板注册表（`editorial.yaml`、`prompts.yaml` 的 `polish.zh.v1`）。

### C. Phase 13：球迷关注情境与模块化编排（已实现，2026-08-11）

- 已实现可叠加 Editorial Context（迁移 0014，`contexts.yaml`）与 Story 分类（`classification.yaml`）。
- 已实现内容模块编排（`editorial.yaml` 模块注册表），空模块不输出，头条守卫禁止低可信传闻进入事实型头条。
- Confidence/Content Priority 分离；排序分项、强规则与人工覆盖均可解释、可审计（`ranking.yaml`、`review`）。

### D. Phase 14～15：转会情报与信源反馈闭环

- 已实现 TransferCase/Claim/Outcome 与可回放概率快照（迁移 0015，`transfers.yaml`）：转载按 origin 合并，`aborted_external` 不误罚来源。
- 已实现八类 Outcome 口径；官宣终态不再输出概率区间。
- 已实现（Phase 15）：Reporter/Organization 可靠度 Beta 更新并显示样本量、Wilson 区间与漂移（迁移 0016，`reliability.yaml`）；从文章外链自动发现 SourceCandidate 但不自动启用；新信源继续执行 Dossier、robots/ToS/版权和技术审批（`discovery approve`）。

### E. Phase 16：比赛、国家队与社交素材（结构化数据基线已实现）

- 已接入赛程、首发、球员出场、阵容归属和国脚征召的确定性录入与 Context 信号；第三方赛果/统计 Provider 与发布会转录仍待逐项批准。
- 历史交锋、技术统计和球员表现继续要求来自明确 Provider，不能由 LLM 记忆生成。
- 社交 Evidence 仍是后续扩展；接入时必须保存账号身份、原帖和许可，不采集私人或受限内容。

### F. Phase 17：公众号、音频、视频与有限发布

- 先生成公众号可粘贴内容，再进入草稿箱；自动发布需要单独批准。（草稿箱切片已落地：`club-news wechat preview|push` 等，迁移 `0020`；人工发布命令已按 ADR-0020 落地，全自动正式发布仍需单独批准）
- 音频通过 ScriptSpec→TTS→QC 生产。
- 视频通过 Storyboard→授权素材→配音/字幕→ffmpeg→QC 生产。
- 所有渠道共享 EditionSpec，并记录审核、发布、失败、重试、更正和撤回。

## 4. Profile 示例

| Profile | 主要场景 | 典型模块 | 目标渠道 |
| --- | --- | --- | --- |
| `daily-default` | 普通日 | 官方、综合、简讯、下一场 | MD/HTML/公众号 |
| `transfer-radar` | 转会活跃期 | 官宣、Case 时间线、概率与来源 | MD/HTML/公众号 |
| `matchday-preview` | 赛前 | 对手、交锋、阵容、发布会、关注点 | 公众号/音频 |
| `matchday-result` | 赛后 | 赛果、关键事件、表现、采访 | 全渠道 |
| `national-team-watch` | 国家队窗口 | 征召、出场、表现、伤病 | MD/公众号 |
| `audio-3min` | 每日短播 | 精选模块与播报脚本 | MP3 |
| `video-60s` | 短视频样片 | 头条、两条快讯、下一场 | MP4 |

Profile 是模块、排序、Prompt、布局和渠道规则的组合；不能把所有差异塞进一份 HTML 模板。

## 5. 决策门

- Phase 10 尚未通过：继续人工验证和修正规则，不宣告 MVP 1.0。
- Phase 11～16 的领域实现决策已完成；具体新信源、第三方 Provider 和公开可靠度展示仍需逐项合规批准。
- Phase 17 前必须批准公众号权限、素材版权、TTS/视频成本、人工审核、更正与撤回流程。

## 6. 人与代码的职责

| 工作 | 主要承担者 |
| --- | --- |
| HTTP、解析、存储、时间、规则、概率计算、渲染、调度 | 确定性代码 |
| 分类困难样本、Claim/Fact 抽取、受约束翻译与摘要 | LLM Provider |
| Source Dossier、Outcome 异常核验、排序校准、发布批准 | 人工编辑/负责人 |
| 自动触发 | Scheduled task / cron / CI 等可替换适配器 |

核心边界保持不变：AI 不是爬虫、数据库、事实源、调度器或最终审批人。

## 7. 长期方向

完成 Phase 17 并获得实际使用证据后，再评估：

- 多俱乐部与跨俱乐部 Article/Evidence 去重；
- 远程多用户审阅、真实认证和审批协作；
- 搜索、趋势、订阅与个性化 Edition；
- PostgreSQL、对象存储、队列和 Worker；
- 更多语言、渠道和商业化合规。

这些能力不属于当前阶段，必须由真实用户、质量、容量和合规数据触发。
