# 产品演进总览：从固定日报到模块化多渠道新闻平台

- 状态：规划文档（Phase 11/12/13/14/15/16 已实现）
- 更新日期：2026-08-11
- 当前阶段：Phase 10 影子运行观察待执行；Phase 11/12/13/14/15/16（可重放 EditionSpec、多 Profile/Prompt/模板、Story 分类 + Context + 排序、转会 Claim 账本、信源发现与可靠度、比赛/国脚结构化数据）已实现

## 1. 文档职责

本文回答“产品按什么方向演进”，不重复详细表结构和节点规格：

- 阶段顺序、任务和退出条件：`ROADMAP.md`。
- 功能、业务规则、表结构、配置和验收场景：`docs/design/modular-editorial-platform.md`。
- 当前已实现架构：`docs/architecture.md`。
- 关键决策：`docs/adr/README.md`。

本文中的 Phase 17 为规划，不表示已经实现；Phase 11/12/13/14/15/16 已按 ROADMAP 实现（EditionSpec、输入快照重放、Profile/Prompt/模板注册表、多模板渲染、Story 分类 + Editorial Context + 可解释排序、转会 Claim 账本与概率快照、信源候选发现 + 健康度/可靠度、比赛/国脚结构化数据与赛程驱动 Context）。

## 2. 总体方向

```mermaid
flowchart LR
  A["0.10.1 固定日报 + EditionSpec + 情境排序 + 转会账本 + 发现/可靠度 + 赛程数据 + A/B实验+对比报告"] --> B["Phase 10 质量验收"]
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
- 当前阶段不实现多模板、转会概率、自动发现或发布代码。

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

### E. Phase 16：比赛、国家队与社交素材

- 接入赛程、首发、赛果、球员出场、国脚征召和发布会等结构化证据。
- 历史交锋、技术统计和球员表现必须来自明确 Provider，不能由 LLM 记忆生成。
- 社交内容保存账号身份、原帖和许可；不采集私人或受限内容。

### F. Phase 17：公众号、音频、视频与有限发布

- 先生成公众号可粘贴内容，再进入草稿箱；自动发布需要单独批准。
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

- Phase 10 未通过：继续人工验证和修正规则，不进入产品化代码。
- Phase 11 前：批准 Artifact 保留、历史重放和旧日报兼容方案。
- Phase 13 前：批准模块目录、球队范围、Context 信号和排序标注集。
- Phase 14 前：批准 Claim/Outcome 口径和概率展示方式。
- Phase 15 前：批准 Search/API 预算、Dossier 审批流程和最低可靠度样本量。
- Phase 16 前：批准数据 Provider、许可、统计口径和实体对齐。
- Phase 17 前：批准公众号权限、素材版权、TTS/视频成本、人工审核和更正流程。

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
- 轻量审阅后台、权限和多用户审批；
- 搜索、趋势、订阅与个性化 Edition；
- PostgreSQL、对象存储、队列和 Worker；
- 更多语言、渠道和商业化合规。

这些能力不属于当前阶段，必须由真实用户、质量、容量和合规数据触发。
