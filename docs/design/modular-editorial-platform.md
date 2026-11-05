# 模块化、情境化足球新闻生产平台详细设计

- 文档状态：Phase 11/12/13/14/15/16 已实现；Phase 17 公众号草稿与人工发布切片已有代码，其余多渠道能力规划中
- 最近核查：2026-10-03；真实账号与 Phase 10 尚未验收，优先任务见 [项目进展](../project-status.md)
- 版本：`1.0`
- 日期：2026-08-11
- 适用范围：MVP 1.0 通过 Phase 10 验收后的 Phase 11～17（Phase 11/12/13/14/15/16 已实现）
- 当前实现基线：`0.11.0`、Alembic `0019`（内容平台 Phase 1～16 + 本地管理控制台）

> 本文是后续产品化阶段的详细功能设计，其中 Phase 11/12/13/14/15/16（Stage Artifact、EditionSpec、Profile/Prompt/模板注册表、多渲染、Story 分类 + Editorial Context + 可解释排序、转会 Claim 账本与概率快照、信源候选发现 + 健康度/可靠度、比赛/国脚结构化数据与赛程驱动 Context）已按 ROADMAP 实现，其余阶段仍不表示相关表、命令、配置或能力已经存在。当前可运行能力以 `README.md`、代码、迁移和 `docs/operations/runbook.md` 为准；实施顺序与退出条件以 `ROADMAP.md` 为准。

## 1. 设计目标

把当前“固定顺序、固定三栏目、固定 Markdown/HTML 样式”的每日新闻流水线，演进为可独立执行、可重放、可组合、可解释、可多渠道输出的足球俱乐部新闻生产平台。

目标能力：

1. 每个稳定处理节点均可独立执行，并能明确选择输入快照、业务日期、范围和规则版本。
2. 同一天可以基于同一事实集合生成多份内容版本，例如每日综合版、转会雷达、赛前版和赛后版。
3. 内容选择、模块顺序、写作 Prompt、视觉模板和发布渠道彼此解耦。
4. 根据转会窗口、比赛状态、国家队窗口、大赛和突发事件动态调整模块优先级。
5. 转会消息以 Claim 为评价单元，区分“消息错误”和“消息正确但交易因外部原因失败”。
6. 信源可以自动发现候选，但必须经过合规档案、技术验证和人工批准后才能启用。
7. 文稿、公众号、音频和视频共享同一份可追溯的结构化编辑版本。

## 2. 非目标与边界

Phase 17 不因本设计自动获得以下授权：

- 不绕过登录、付费墙、验证码、robots、ToS 或平台 API 限制。
- 不自动启用新信源，不自动把搜索结果视为可信来源。
- 不使用 LLM 记忆、常识或推测补充新闻事实、历史战绩和球员数据。
- 不在质量门槛未通过时自动对外发布。
- 不因为未来存在多格式需求而提前引入队列、对象存储、PostgreSQL 或分布式 Worker；只有实测瓶颈才能触发基础设施升级 ADR。
- 不把女性球队、青年梯队和一线队写成不可配置的固定价值排序；各俱乐部编辑政策可独立配置。

## 3. 当前基线与主要缺口

### 3.1 已确认的当前能力

- `collect`、`normalize`、`dedupe`、`provenance`、`stories`、`facts`、`score`、`classify`、`context`、`rank`、`edit`、`report` 已暴露独立 CLI。
- `run` 固定执行 collect→normalize→dedupe→provenance→stories→facts→score→classify→context→rank→edit→report→cards→wechat，并支持 `--resume-from` 与 `--dry-run`。
- `StoryDecision` 已分离 Confidence 与 Importance。
- `DailyReport` 先生成结构化 JSON，再确定性渲染 Markdown、HTML 和卡片。
- 来源、记者和评分已有 YAML 配置入口；运行数据保存在 SQLite。
- Phase 11/12 已实现：`stage_artifacts/stage_artifact_inputs/input_snapshots/edition_runs/edition_modules/edition_items/render_artifacts`（迁移 0012/0013）；`compose`/`render`/`snapshots` 命令；`editorial.yaml` Profile 与模板注册表；`prompts.yaml` Prompt 注册表；`report` 兼容入口。
- Phase 13 已实现：`story_classifications/editorial_contexts/rank_decisions/review_actions`（迁移 0014）；`classify/context/rank/review` 命令；`classification.yaml/contexts.yaml/ranking.yaml`；`compose` 按内容模块编排，空模块不输出，头条守卫禁止低可信传闻进入事实型头条。
- Phase 14 已实现：`transfer_cases/transfer_claims/transfer_claim_evidence/transfer_claim_outcomes/transfer_probability_snapshots`（迁移 0015）；`transfers.yaml`；`transfer/transfer-outcome` 命令；转载按 origin 合并；`aborted_external` 不误罚来源；概率快照追加写可回放。
- Phase 15 已实现：`source_candidates/source_candidate_evidence/source_health_snapshots/reliability_snapshots`（迁移 0016）；`reliability.yaml`；`discovery/health/reliability` 命令；候选必须 Dossier 审批、绝不自动启用；可靠度 Beta 更新展示样本/区间。
- Phase 16 已实现：`fixtures/lineups/player_appearances/squad_memberships/national_team_callups`（迁移 0017）；`match.yaml`；`match` 命令；Context 由赛程/征召自动驱动，国脚模块只含有效成员。
- Phase 17 草稿箱切片已实现：`config/wechat.yaml`、迁移 `0020` `publication_records`；`club-news wechat preview|push|list|get|delete` 把 Edition 按梅阿查模板确定性渲染后仅推送微信公众号草稿箱（不自动发布）。
- 自我进化已实现：A/B 权重实验（迁移 0018 `experiment_runs`），`experiment run/list/decide/report [--write-back]` 把人工校准变成受控实验并自动产出对比报告。

### 3.2 已确认的缺口与已解决项

Phase 11/12 已解决：

- 独立命令可固定输入：`input_snapshots`（迁移 0013），`compose --as-of/--input-run/--input-snapshot` 支持历史重放。
- 同日多版本：`edition_runs` 以 `(club_id, business_date, profile_id, profile_version, input_snapshot_id)` 唯一，`daily-default` 与 `transfer-radar` 可并存。
- 模板与 Prompt 注册：`editorial.yaml` 注册 Profile 与模板主题，`prompts.yaml` 注册 `polish.zh.v1`；模板只表达不携带事实。
- 官方来源判定改为 Source `authority` 角色；中文编辑系统 Prompt 迁入注册表；`report` 保留为旧日报+默认 Edition 的兼容入口。
- `run` 全流水线已接入 `classify → context → rank`（14 节点，含 wechat 末节点），Story 重建后自动补算 Phase 13 产物；中文编辑带重试与单篇归因。

当前仍存在的缺口：

- 完整 `run` 已汇总 all-failed（终止并记 `FAILED`）与 partial（`PARTIAL_SUCCESS` 并禁止本次自动推草稿）；required Source 配置与续跑健康度仍缺失。
- `--dry-run` 已回滚数据库、隔离产物并跳过全部微信请求；仍调用采集 HTTP 与编辑模型。
- `report` 阶段会生成卡片，随后 `cards` 阶段再次渲染；卡片尚无独立 CLI，阶段边界需要在 Phase 10 收口。
- Phase 13 排序、Phase 14 概率与 Phase 15 可靠度模型已实现但仍是待校准初值；需要影子运行标注与 Claim Outcome 样本。
- Phase 16 已提供赛程、阵容、出场、归属和征召的确定性录入模型；第三方统计/赛果 Provider、发布会转录与社交 Evidence 仍需合规和数据口径决策。
- 0.11.0 已实现回环本地控制台及公众号草稿/人工发布切片；配置 Draft/发布、远程多用户认证、全自动正式发布与其余 Phase 17 能力未实现。公众号防重复创建与状态/恢复已修复，真实账号草稿 API 已联通；手机异常继续排查，自动运行前还需 T3 健康度与输入绑定。

契约与编辑中间层已有实现；下一步维护现有公众号切片，先修可靠性、联调草稿并积累质量证据，再评估音视频和自动正式发布。

## 4. 当前内容架构与 Phase 17 扩展

```mermaid
flowchart LR
  A["Source / Evidence Adapters"] --> B["Normalize + Duplicate"]
  B --> C["Provenance + Story + Fact"]
  C --> D["Classification + Base Decision"]
  D --> E["Editorial Context"]
  E --> F["Module Assignment"]
  F --> G["Contextual Ranking"]
  G --> H["Edition Compose"]
  H --> I["EditionSpec"]
  I --> J1["Markdown / HTML"]
  I --> J2["WeChat"]
  I --> J3["Audio Production"]
  I --> J4["Video Production"]
  J1 --> K["Review / Publish"]
  J2 --> K
  J3 --> K
  J4 --> K

  L["Claim Outcomes / Human Corrections"] --> M["Reliability Snapshots"]
  M --> D
```

### 4.1 分层职责

| 层 | 回答的问题 | 不允许做的事 |
| --- | --- | --- |
| Evidence | 外部材料是什么、从哪里来 | 决定是否发布 |
| Story/Fact | 发生了什么、哪些证据支持或反驳 | 根据渠道改写事实 |
| Base Decision | 证据可信度与基础编辑价值如何 | 根据模板改变证据强度 |
| Context/Ranking | 球迷此刻更关心什么、应如何排序 | 将热度当成可信度 |
| Edition | 本期选择哪些模块与 Story | 发明内容填满栏目 |
| Render/Production | 如何呈现为文稿、音频或视频 | 改变 Edition 中的事实、顺序或限定语 |
| Review/Publish | 是否批准以及发布到哪里 | 绕过人工闸门和合规检查 |

## 5. 阶段执行契约

“有独立 CLI”不等于“节点真正独立”。每个稳定阶段必须声明并持久化以下契约：

当前已用 `StageCapability` 描述 14 节点的输入/输出类型、配置区和副作用，并为 compose/Edition/Render 建立输入快照与 Artifact DAG；下表是完整节点契约的目标，collect～edit 尚未全部持久化这些字段。

| 字段 | 含义 |
| --- | --- |
| `stage_id` | 稳定阶段 ID，例如 `context`、`compose`、`render` |
| `contract_version` | 输入输出 Schema 版本 |
| `input_snapshot_id` | 本次读取的不可变上游快照 |
| `scope` | club、business_date、story、edition 等处理范围 |
| `rules_version` | 确定性规则版本 |
| `prompt_versions` | 本阶段实际使用的 Prompt ID/版本 |
| `config_hash` | 完整静态配置哈希 |
| `idempotency_key` | 同一输入与规则重复执行时的唯一键 |
| `read_set/write_set` | 允许读取和写入的表/Artifact 类型 |
| `failure_policy` | fail、degrade、skip、hold 或人工介入 |
| `metrics` | 输入数、输出数、跳过数、错误数、耗时、成本 |

### 5.1 目标阶段图

| 阶段 | 输入 | 输出 | 是否允许 LLM | 主要副作用 |
| --- | --- | --- | --- | --- |
| `collect` | SourceConfig、时间窗 | NewsItem、RetrievedArtifact | 否 | 网络、SQLite |
| `normalize` | NewsItem 快照 | 规范化字段 | 否 | SQLite |
| `dedupe` | 规范化 NewsItem | DedupCandidate | 否 | SQLite |
| `provenance` | NewsItem、ReporterConfig | ProvenanceEdge | 受限增强 | SQLite |
| `stories` | NewsItem、Provenance | Story、StoryMember | 困难候选复核 | SQLite |
| `facts` | Story 材料 | Fact、FactEvidence | 允许结构化抽取 | SQLite |
| `classify` | Story、Fact | StoryClassification | 允许受限分类 | SQLite |
| `score` | Fact、Provenance、分类 | BaseDecision | 否 | SQLite |
| `context` | 业务日期、赛历、活跃 Story | EditorialContext | 可解释辅助，不作唯一决策 | SQLite |
| `rank` | BaseDecision、Context | ModuleCandidate、RankDecision | 否 | SQLite |
| `edit` | 选中 Story、批准 Fact | 语言版本 | 允许受约束生成 | SQLite |
| `compose` | 排序结果、EditionProfile | EditionSpec | 可用于模块摘要 | SQLite/JSON Artifact |
| `render` | EditionSpec、Template | RenderArtifact | 否 | 文件 |
| `produce_audio` | EditionSpec、AudioProfile | AudioArtifact | 脚本/TTS Provider | 文件/外部 API |
| `produce_video` | EditionSpec、VideoProfile、MediaAsset | VideoArtifact | 分镜辅助 | 文件/外部工具 |
| `review` | Edition 与 Artifact | ReviewDecision | 否 | SQLite |
| `publish` | 已批准 Artifact | PublicationRecord | 否 | 外部发布副作用 |

### 5.2 目标命令语义

以下示例中 `compose`、`render` 已可用；统一的 `stage run` 仍是规划接口：

```powershell
club-news stage run context --club inter --date 2026-08-11 --input-run-id <run>
club-news compose --club inter --date 2026-08-11 --profile daily-default
club-news render <edition> --template inter-navy --format html
club-news render <edition> --template daily-clean --format md
```

兼容策略：保留当前独立命令；`report` 在迁移期作为 `compose + default render` 的快捷入口。旧 `daily_reports` 在 EditionSpec v1 稳定并完成兼容迁移前继续可读，不做破坏性替换。

### 5.3 重放与幂等

- `--resume-from` 只能跳过阶段，未来还必须校验上游 Artifact 与当前配置是否兼容。
- `--input-run-id` 固定输入；未指定时只能选择规则定义的“最新兼容成功快照”，并在执行报告中写明。
- `--as-of` 控制可见数据上限，防止重放历史日报时读取未来新闻。
- 单 Story 重算不得删除其他 Story 的结果。
- Renderer 必须是纯函数：相同 EditionSpec、模板版本和 Renderer 版本产生相同内容 hash。

## 6. EditionProfile、模板与 Prompt

### 6.1 不使用一个“模板”承担所有职责

`edition_profile` 是可选预设，组合以下配置：

```text
edition_profile
├── module_policy
├── ranking_policy
├── prompt_profile
├── layout_template
└── channel_profile
```

- `module_policy`：选择哪些内容模块及容量。
- `ranking_policy`：上下文权重、强制层级、去重和多样性规则。
- `prompt_profile`：标题、摘要、正文、播报稿的语言风格。
- `layout_template`：Markdown/HTML/卡片的结构和视觉样式。
- `channel_profile`：公众号、网站、音频、视频的长度、图片、链接和审核限制。

### 6.2 Profile 选择优先级

以下是目标优先级；当前实现仅支持 CLI 显式指定，其次使用 `editorial.yaml` 的全局 `default_profile`。任务/Context/Club 多级路由和 `selection_reason` 尚未实现。

```text
CLI 显式指定
> 调度任务指定
> Editorial Context 自动路由
> Club 默认 profile
> 全局默认 profile
```

目标实现中每次自动选择都必须保存 `selection_reason`，人工覆盖必须保存操作者、原因和失效时间；当前不得把该目标描述成已落库能力。

### 6.3 配置文件：当前实现与规划

| 文件 | 状态 | 职责 |
| --- | --- | --- |
| `config/editorial.yaml` | 已实现 | Profile、模块、容量、模板注册与默认项 |
| `config/contexts.yaml` | 已实现 | 情境信号、窗口和叠加规则 |
| `config/ranking.yaml` | 已实现 | 强规则、层级、分项权重 |
| `config/reliability.yaml` | 已实现 | 先验、评价窗口、最小样本量 |
| `config/prompts.yaml` | 已实现 | Prompt ID、版本、输入/输出 Schema |
| `config/channels.yaml` | Phase 17 规划 | 渠道能力、长度、审核与发布限制 |

早期设计中的独立 `edition_profiles.yaml/templates.yaml` 已合并进 `editorial.yaml`，不得再按规划示例假定其存在。

以下示例仅用于说明 Profile 组合概念，不是当前 `editorial.yaml` 的可直接复制 Schema：

```yaml
schema_version: 1
default_profile: daily-default
profiles:
  - id: matchday-preview
    module_policy: matchday-preview-v1
    ranking_policy: matchday-v1
    prompt_profile: zh-factual-v2
    layout_template: article-clean-v1
    channel_profile: markdown-default-v1
```

### 6.4 Prompt 治理

每个 Prompt 必须声明：

- 稳定 ID、版本和用途。
- 输入 Schema、输出 JSON Schema、允许读取的 Fact 状态。
- 明确的“不可信材料”边界。
- 禁止补充的字段和不确定性表达规则。
- 固定回归样本、事实引用率和注入测试。
- Provider 能力要求、超时、重试、预算与降级策略。

模板决定表达，不决定事实；Prompt 可以改写措辞，不得改变证据关系、Confidence、Priority 或 Transfer Probability。

## 7. 结构化 EditionSpec

EditionSpec 是内容与渠道之间的稳定契约，建议至少包含：

```text
edition_id
club_id
business_date
profile_id/profile_version
context_snapshot_id
input_snapshot_id
title/subtitle/summary
modules[]
source_index[]
review_status
schema_version
config_hash
created_at
```

每个 Module：

```text
module_id
module_type
title
position
priority_tier
items[]
render_hints
```

每个 Item：

```text
story_id
title
summary/body
confidence
content_priority
certainty_label
delta
fact_ids[]
source_refs[]
transfer_case_id (optional)
render_hints
```

`render_hints` 只能表达诸如“适合作封面候选、建议紧凑显示、允许卡片化”，Renderer 可以忽略；它不能携带新事实。

## 8. Editorial Context

### 8.1 情境不是互斥枚举

同一天可以同时处于转会窗口和赛前阶段。`EditorialContext` 应保存多个 0～1 权重及证据：

| Context | 主要信号 |
| --- | --- |
| `transfer_window` | 官方窗口日期、转会 Story 密度 |
| `pre_match` | 距离开球、发布会、阵容可用性 |
| `matchday` | 比赛进行状态、首发、事件流 |
| `post_match` | 赛果、采访、评分、伤病更新 |
| `international_break` | 官方赛历、征召和国家队比赛 |
| `major_tournament` | 大赛赛历、参赛国脚 |
| `season_opening` | 赛季开始、注册与阵容变化 |
| `season_run_in` | 冠军/欧战/保级关键阶段 |
| `crisis_or_breaking` | 教练变动、重大伤病、纪律或管理事件 |
| `regular_day` | 无强情境时的基础内容组合 |

### 8.2 信号来源

- 俱乐部、联赛、杯赛和国家队官方赛历。
- 距开球时间和比赛状态。
- 官方首发、赛果、发布会和公告。
- 活跃 Story 的类别密度与变化速度。
- 人工覆盖；覆盖必须带原因、操作者、创建时间和失效时间。

大赛年份不得通过硬编码年份判断，应由赛事日历和球员征召数据触发。

## 9. 模块体系

| 模块 ID | 主要内容 | 激活/提升信号 | 降级/禁止条件 |
| --- | --- | --- | --- |
| `official_alert` | 官宣、公告、续约、任免 | 官方确认 | 官方源不可用且无镜像证据 |
| `transfer_radar` | 传闻、接触、谈判、报价、体检、官宣 | 转会窗口、TransferCase 更新 | 无可追溯 Claim |
| `match_center` | 对手、历史交锋、首发、赛果、表现 | 临近/进行/刚结束比赛 | 无结构化赛程或可靠证据 |
| `press_conference` | 赛前/赛后发布会和采访 | 官方实录、可靠转录 | 仅二手断章取义且无原链 |
| `availability` | 伤病、停赛、复出和轮换 | 阵容状态变化 | 医疗推断超出来源 |
| `national_team_watch` | 征召、出场、进球、伤病、回归 | 国家队窗口、大赛 | 无可验证出场数据 |
| `training` | 训练与备战 | 官方训练素材 | 低信息量重复内容 |
| `academy_watch` | 预备队、青年队和青训 | 对应比赛/重大进展 | 超出 profile 容量 |
| `player_life` | 公益、生活、社交故事 | 原始社交或授权素材 | 隐私、版权或真实性风险 |
| `club_business` | 财务、赞助、球场、管理 | 实质性变化 | 纯营销软文且价值低 |
| `history_data` | 纪念日、历史数据、里程碑 | 日期/比赛触发 | 数据来源不可验证 |
| `fact_check` | 冲突、辟谣和澄清 | Contradiction/官方辟谣 | 证据不足以澄清 |
| `next_up` | 下一场与未来关注点 | 已验证赛程 | 赛程不确定或延期未更新 |

模块为空时不输出，不为满足模板结构生成填充内容。

## 10. 优先级与排序规则

### 10.1 三个分数必须分离

- `confidence`：证据强度，控制能否发布和限定语。
- `content_priority`：当前编辑价值，控制排序和篇幅。
- `transfer_probability`：某个 TransferCase 达成的估计，仅用于转会模块。

### 10.2 先执行发布资格与强规则

1. 无来源事实、禁止状态 Fact、来源冲突未正确限定：`hold`。
2. 官方转会确认：强制进入转会模块最高层，并替代同一 Case 的普通传闻标题。
3. 正式首发、赛果、重大伤病和教练变动在对应时间窗口进入强制关注层。
4. required Source 失败时按模块降级，不允许模板绕过。
5. 低 Confidence 的热门传闻可进入明确标注的 Rumor 区，但不得伪装成事实头条。

### 10.3 排序层级

建议先产生可解释层级，再在层级内排序：

```text
P0 mandatory
P1 high
P2 normal
P3 filler
HOLD
```

同一层级内的初始公式：

```text
content_priority = 100 × (
  0.22 × base_importance
+ 0.20 × context_match
+ 0.15 × urgency
+ 0.12 × freshness
+ 0.10 × delta_novelty
+ 0.10 × team_scope
+ 0.06 × fan_interest
+ 0.05 × diversity_adjustment
)
```

权重是待校准初值，必须通过 Phase 10/13 人工标注集批准后生效。解释中保存每个分项、规则命中和版本。

### 10.4 球队范围

建议枚举：

```text
first_team / reserve / primavera / academy / women / legends / club_wide
```

一线队、预备队/Primavera、青年梯队的默认权重可以递减，但必须在 Club 编辑配置中声明。女足不是青年层级，应使用独立权重和专属 profile 决策。

### 10.5 多样性与去拥挤

- 同一 TransferCase 不得占据多个头条位，可保留一个主项和若干时间线更新。
- 同一球员的多条低增量内容进行衰减。
- 在达到最低价值门槛后，允许模块多样性修正；不得为了多样性放行低可信或低价值内容。
- 人工置顶、降权、隐藏必须形成 `ReviewAction`，不能无痕修改排序。

## 11. 转会情报设计

### 11.1 TransferCase 生命周期

```mermaid
stateDiagram-v2
  [*] --> Rumor
  Rumor --> Contact
  Contact --> Negotiation
  Negotiation --> Bid
  Bid --> Agreement
  Agreement --> TravelMedical
  TravelMedical --> Signed
  Signed --> Official
  Rumor --> Refuted
  Contact --> Stalled
  Negotiation --> Aborted
  Bid --> Aborted
  Agreement --> Aborted
  TravelMedical --> AbortedExternal
```

状态仅表示当前证据支持的最高阶段，不表示交易必然完成。允许回退、并行竞争方和重新激活。

### 11.2 Claim 是信誉评价单元

`TransferClaim` 应记录：

- 声称者和实际 Publisher。
- 发布时间与首次采集时间。
- 球员、出发俱乐部、目标俱乐部和方向。
- Claim 类型：interest/contact/negotiation/bid/agreement/travel/medical/signed/official/negative。
- 原始文字、结构化语义、条件、时间范围和证据 URL。
- 是否为转载、其 origin Claim 和解析置信度。

后续核验的是“当时具体声称了什么”，而不是简单比较最终是否官宣。

### 11.3 Outcome 分类

| Outcome | 含义 | 是否更新可靠度 |
| --- | --- | --- |
| `confirmed` | Claim 本身被可靠证据确认 | 正向 |
| `partially_confirmed` | 核心成立，细节有偏差 | 部分正向 |
| `refuted` | Claim 被可靠证据否定 | 负向 |
| `fabricated_or_unfounded` | 无依据且与可靠材料冲突 | 强负向 |
| `aborted_external` | Claim 正确，但体检、注册、临时决定等外因中止 | 中性 |
| `changed_after_report` | 报道后客观状态改变 | 中性或弱影响 |
| `expired_unknown` | 超过窗口仍无法确认 | 不更新 |
| `superseded` | 被更具体的新 Claim 替代 | 不重复计分 |

例如“球员已抵达体检”后来因体检失败没有签约，应将抵达/体检 Claim 记为 confirmed，将交易 Case 记为 aborted_external，不能处罚该消息来源。

### 11.4 可靠度模型

可靠度 Key 至少包含：

```text
subject_type + subject_id + topic + claim_type + evaluation_window
```

其中 subject 可以是 Reporter 或 Organization。系统必须显示样本量、先验、有效样本、估计值、可信区间和更新时间；不同 Topic 不共享一个看似精确的总分。

初期使用带先验的加权 Beta/Bayesian 更新即可，待样本足够后再评估分层模型。转载 Claim 不增加独立样本；同一原始 Claim 的多篇转载只评价一次。

### 11.5 转会概率

LLM 只负责 Claim 抽取和语义归类，概率由可重放的确定性模型或经批准的校准模型计算：

```text
P(完成) = calibrate(
  case_stage,
  transfer_direction,
  window_state,
  source_reliability,
  independent_origins,
  evidence_quality,
  contradictions,
  freshness
)
```

- 官宣前优先展示区间和等级，不展示虚假精确度。
- 每次概率变化保存输入证据、分项和模型版本。
- `Official` 是终态确认，不再显示“约 99%”。
- 概率高不等于允许省略“据报道”等来源限定语。

## 12. 信源自动发现

### 12.1 生命周期

```text
discovered
→ deduplicated
→ profiled
→ dossier_pending
→ technical_tested
→ approved
→ enabled
→ suspended/retired
```

只有 `approved` 后才能修改 `sources.yaml` 为 enabled。自动发现不能直接创建生产 SourceConfig。

### 12.2 发现入口

- 已启用文章中的外链、署名、引用媒体和社交账号。
- 已知 Reporter 的公开主页或官方账号。
- Web Search 的补漏结果。
- 人工提交候选。

### 12.3 候选指标

- 被可靠来源引用次数。
- 原创 Story/Claim 数，而不是文章总数。
- 比现有来源更早且最终可验证的 Claim 数。
- 转载率、来源不明率和 SEO 噪声率。
- 抓取成功率、解析稳定性、延迟和更新频率。
- ToS、robots、版权、图片和全文留存状态。

候选信誉不能只由 LLM 主观评价，所有结论必须能回溯到候选证据和人工审批记录。

## 13. 比赛、国家队与社交证据

普通 `NewsItem` 适合文章，但无法可靠承载首发、赛果、球员出场和社交帖子。长期建议引入统一 Evidence 概念，并保留类型化 Payload：

```text
EvidenceItem
├── article
├── social_post
├── official_statement
├── fixture_record
├── lineup_record
├── player_appearance
├── transcript
└── media_asset
```

每种 Evidence 必须具有 source、原始 URL/外部 ID、采集时间、事件时间、内容 hash、许可状态和解析版本。

### 13.1 Match Center 需要的数据

- 赛程、赛事、轮次、场地、开球时间和状态。
- 首发、替补、阵型和临时变更。
- 比分、进球、红黄牌、换人等事件。
- 可靠技术统计及 Provider 口径。
- 赛前/赛后发布会原文或可验证转录。
- 历史交锋必须来自结构化数据或明确来源，不能由 LLM 记忆生成。

### 13.2 National Team Watch 需要的数据

- 球员与俱乐部有效期关系。
- 国家队征召、退队、出场、首发、分钟、进球、助攻和伤病。
- 大赛与普通友谊赛的赛事权重。
- 回归俱乐部时间和可用性影响。

### 13.3 社交内容边界

- 优先官方 API、公开嵌入或允许的公开页面。
- 保存原始账号身份和帖子 URL，不把截图当作唯一证据。
- 不采集私人账号、删除后绕过访问的内容或超出合理新闻用途的个人信息。
- 图片和视频需要单独的授权/引用状态，能读到不代表能再发布。

## 14. 数据表基线与 Phase 17 规划

14.1～14.5 的领域表已通过迁移 0012～0017 实现，`publication_records` 已由迁移 0020 实现；字段表保留设计意图摘要，精确 Schema 以 `src/club_news/storage/models.py` 与 Alembic 为准。媒体 Artifact 与其余渠道扩展仍规划，不得将建议字段描述为实际存储字段。

### 14.1 阶段与 Artifact（Phase 11）

#### `stage_artifacts`

| 字段 | 类型建议 | 说明 |
| --- | --- | --- |
| `id` | UUID | Artifact ID |
| `job_run_id/stage_run_id` | FK | 生产它的运行 |
| `artifact_type` | varchar | story_snapshot/context/edition/render 等 |
| `contract_version` | varchar | Schema 版本 |
| `scope_key` | varchar | club/date/story/edition 范围 |
| `content_hash` | char(64) | 内容 hash |
| `storage_ref` | text/json | DB 快照或文件引用 |
| `config_hash` | char(64) | 配置 hash |
| `created_at` | datetime | UTC |

唯一建议：`(artifact_type, scope_key, contract_version, content_hash)`。

#### `stage_artifact_inputs`

记录输出 Artifact 使用了哪些输入 Artifact，形成可追溯 DAG。唯一建议：`(output_artifact_id, input_artifact_id, role)`。

### 14.2 分类、情境与排序（Phase 13）

#### `story_classifications`

`story_id`、`category`、`team_scope`、`competition_id`、`method`、`confidence`、`rules_version`、`evidence`、`created_at`。

#### `editorial_contexts`

`club_id`、`business_date`、`context_type`、`weight`、`method`、`evidence`、`rules_version`、`manual_override`、`expires_at`。

唯一建议：`(club_id, business_date, context_type, rules_version)`。

#### `rank_decisions`

`story_id`、`module_id`、`priority_tier`、`content_priority`、各分项 JSON、规则命中、`context_snapshot_id`、`rules_version`、`created_at`。

### 14.3 Edition 与渠道（Phase 11/12/17）

#### `edition_runs`

`club_id`、`business_date`、`profile_id/version`、`input_snapshot_id`、`context_snapshot_id`、`status`、`schema_version`、`config_hash`、`created_at/updated_at`。

幂等唯一建议：`(club_id, business_date, profile_id, profile_version, input_snapshot_id)`。

#### `edition_modules`

`edition_id`、`module_id/type`、`title`、`position`、`priority_tier`、`render_hints`。唯一：`(edition_id, position)` 和 `(edition_id, module_id)`。

#### `edition_items`

`edition_module_id`、`story_id`、`position`、`title/body`、`confidence`、`content_priority`、`certainty_label`、`fact_refs`、`source_refs`、`content_hash`。

#### `render_artifacts`

`edition_id`、`format`、`template_id/version`、`renderer_version`、`path`、`content_hash`、`status`、`error`、`created_at`。

唯一建议：`(edition_id, format, template_id, template_version, renderer_version)`。

#### `review_actions`

`target_type/id`、`action`、`reason_code`、`note`、`actor`、`before/after`、`created_at`。用于置顶、降权、隐藏、修改、批准和驳回。

#### `publication_records`

已实现字段：`id`、`club_id`、`business_date`、`edition_id`、`channel_id`、`render_artifact_id`、`status`、`external_id`、`external_url`、`payload`、`attempt_count`、`last_error`、`created_at`、`updated_at`。唯一键 `(edition_id, channel_id)` 约束本地记录；同内容/账号复用草稿，新增前持久化意图，远端结果不确定时禁止盲重试。`approved_by/approved_at/published_at` 是后续建议，不是当前表字段。

### 14.4 转会与可靠度（Phase 14/15）

#### `transfer_cases`

`club_id`、`player_entity_id`、`from_club_entity_id`、`to_club_entity_id`、`direction`、`current_stage`、`status`、`first_seen_at`、`last_seen_at`、`official_evidence_id`。

#### `transfer_claims`

`case_id`、`claim_type`、`claim_text`、`subject/reporter/org`、`origin_news_item_id`、`published_at`、`time_horizon`、`conditions`、`extraction_method/version`。

#### `transfer_claim_evidence`

`claim_id`、`evidence_id/news_item_id`、`role`、`is_independent_origin`、`snippet`、`url`。

#### `transfer_claim_outcomes`

`claim_id`、`outcome`、`resolved_at`、`resolver_method`、`evidence_refs`、`external_cause`、`reviewed_by`、`note`。

#### `reliability_snapshots`

`subject_type/id`、`topic`、`claim_type`、`window_start/end`、`prior_alpha/beta`、`effective_samples`、`estimate`、`lower/upper_bound`、`model_version`、`created_at`。

#### `transfer_probability_snapshots`

`case_id`、`stage`、`probability_low/high`、`label`、`feature_breakdown`、`model_version`、`evidence_cutoff_at`、`created_at`。

### 14.5 Discovery 与结构化足球数据（Phase 15/16）

- `source_candidates`：候选身份、域名/账号、状态、发现方法、合规状态、风险等级。
- `source_candidate_evidence`：引用、外链、原创 Claim、技术探测和人工备注。
- `source_health_snapshots`：成功率、延迟、解析率、连续失败和观察窗口。
- `fixtures`：赛事、对阵、开球时间、状态、比分和外部 ID。
- `lineups`：Fixture、球队、球员、首发/替补、位置和阵型。
- `player_appearances`：分钟、事件和统计 Provider 口径。
- `squad_memberships`：球员、俱乐部、球队范围和有效期。
- `national_team_callups`：球员、国家队、赛事、状态和有效期。

结构化体育数据必须保存 Provider 与原始记录引用，避免将第三方统计口径误当成绝对事实。

## 15. 输出目录与版本

当前 Edition/Render 基本采用以下目录；`audio/video` 子目录仍是 Phase 17 规划：

```text
outputs/<date>/<club>/
├── execution-report.json
├── progress.json
├── editions/
│   └── <profile>/<edition-id>/
│       ├── edition.json
│       ├── manifest.json
│       ├── markdown/<template>.md
│       ├── html/<template>.html
│       ├── cards/
│       ├── audio/
│       └── video/
└── legacy/
    └── daily-news.*
```

Manifest 至少包含输入 Artifact、配置、Prompt、模板、Renderer/Provider 版本与每个文件 hash。

## 16. 审核与发布闸门

### 16.1 审核检查

- 所有关键声明可追溯至 Fact/Evidence/URL。
- 冲突、单来源和概率性消息具有正确限定语。
- 模块、标题和排序没有越过发布资格规则。
- 图片、音频、视频素材有许可状态。
- Renderer 输出通过链接、长度、HTML 安全、字幕和音量检查。
- required Source 失败或 Artifact 不完整时禁止发布。

### 16.2 发布原则

- 第一阶段只导出草稿或可粘贴内容。
- 第二阶段进入平台草稿箱，仍由人工确认。
- 自动发布必须单独批准，且具有连续人工审核样本、撤回/更正流程和审计记录。
- Publication 失败不得回滚 Edition、Fact 或采集数据。

## 17. 音频和视频生产

音频/视频不是普通布局模板：

```text
EditionSpec
→ ScriptSpec
→ Pronunciation/Duration Check
→ TTS
→ Loudness/QC
→ AudioArtifact
```

```text
EditionSpec
→ StoryboardSpec
→ Licensed Media Selection
→ Voice/Subtitles
→ ffmpeg Render
→ Video QC
→ VideoArtifact
```

需要额外记录 TTS/模型版本、发音词典、素材许可、字幕、时长、合成参数、审核状态和成本。首个视频阶段只做短样片，不直接进入无人值守发布。

## 18. 观测与质量指标

### 18.1 阶段指标

- Stage 成功率、耗时、输入/输出/跳过/错误数。
- Artifact 可重放率与 hash 稳定率。
- LLM 调用量、成本、超时、Schema 失败和降级次数。

### 18.2 编辑质量

- 模块级重大新闻 Recall、Precision、重复率。
- 人工调整率：置顶、降权、隐藏、改模块、改标题。
- Context 判断准确率与人工覆盖率。
- 每个 Profile 的平均审核时间和发布采用率。

### 18.3 转会质量

- Claim 可解析率、可核验率和独立 origin 识别准确率。
- Reporter/Organization 样本量、可靠度区间和时间漂移。
- 概率 Brier Score、分桶校准误差和区间覆盖率。
- `aborted_external` 被错误记为消息失败的数量必须为零。

### 18.4 Discovery 与渠道

- 候选→批准转化率、无效/违规候选率、原创 Claim 贡献率。
- Render 成功率、链接完整率、素材许可覆盖率。
- 发布失败率、人工退回率、更正/撤回数量。

## 19. 安全、合规与隐私

- 所有抓取材料继续视为不可信数据；Prompt 与材料严格分区。
- Discovery 只接受公开入口，不主动探测内网、隐藏 API 或绕过限制。
- 新 Source、社交账号、结构化数据 Provider 均需 Dossier 或等价合规记录。
- 记者信誉和 Claim 评价只用于内部编辑决策；公开展示需确认法律、声誉和申诉风险。
- 人工 ReviewAction 记录只保存必要身份标识，不记录无关个人数据。
- 媒体素材必须保存许可、署名、有效期和使用渠道；缺失时只能使用自有模板资产。

## 20. 分阶段状态与退出条件

详细顺序以 `ROADMAP.md` 为准，功能依赖如下：

| 阶段 | 核心增量 | 主要表/契约 | 退出条件摘要 |
| --- | --- | --- | --- |
| Phase 10 | 影子运行与标注 | 现有质量表 + 扩展人工模板 | 连续质量门槛达标 |
| Phase 11（已实现） | 阶段 Artifact 与 EditionSpec | stage_artifacts、edition_runs | 已支持固定输入重放；旧日报兼容 |
| Phase 12（已实现） | Profile、Prompt、模板与多渲染 | edition_modules/items、render_artifacts | 已支持同一 Edition 多模板稳定输出 |
| Phase 13（已实现，待校准） | Context、模块和动态排序 | classification/context/rank | 功能完成；排序标注集仍需批准 |
| Phase 14（已实现，待校准） | TransferCase/Claim/Outcome | transfer_* | 异常终局口径与概率回放已实现 |
| Phase 15（已实现，待积累样本） | Discovery 与动态可靠度 | source_candidates、reliability_* | 无自动启用；样本量与区间可见 |
| Phase 16（已实现基线） | Match/国家队结构化数据 | fixtures、lineups、appearances 等 | 确定性录入可追溯；第三方 Provider 待批准 |
| Phase 17（公众号切片已有代码，其余规划） | 公众号、音频、视频与发布 | publication_records 已实现、媒体 Artifact 规划 | 先修可靠性并验收真实草稿；全自动发布仍需决策 |

## 21. 验收场景

1. 同一 Fact/Story 快照用 `daily-default` 和 `transfer-radar` 生成两份 Edition，互不覆盖。
2. 同一 Edition 用两套 HTML 模板渲染，内容和来源一致，只有布局变化。
3. 未指定 profile 时按 Club 默认生成；自动选择时能解释命中了哪个 Context。
4. 转会窗口和比赛日前同时激活，系统保留两个模块且根据强规则决定顺序。
5. 一线队官宣转会位于 Transfer 模块首位；普通青年队传闻不越过其优先级。
6. 四家媒体转载同一记者，只形成一个独立 Claim origin。
7. 球员完成体检但因体检失败未签约，体检 Claim 评价为正确，Case 为外部中止。
8. 搜索发现新域名只进入 candidate，未完成 Dossier 时不能被生产采集器解析。
9. 历史日期重放使用 `--as-of` 后不读取未来官宣消息。
10. 音视频素材缺少许可时生产阶段失败或降级为纯模板画面，不影响已生成文稿。

## 22. 待确认决策

Phase 11～16 的基础实现已经完成；下列仍需在相应扩展或 Phase 17 前确认：

- 新增 EditionProfile、模块容量、球队范围权重与编辑风格的校准结果。
- 比赛和球员数据 Provider、许可、成本和统计口径。
- Reporter/Organization 信誉是否仅内部使用，以及人工申诉/修订流程。
- 转会概率是否对外展示数值、区间还是等级。
- 公众号账号类型、API 权限、外链和图片策略。
- TTS、音视频素材和音乐授权方案。
- 人工审核责任人、允许耗时、置顶/降权权限与审计保留期。

## 23. 维护规则与证据

### 已确认

- 当前阶段、表结构、CLI、EditionSpec 与固定日报实现：代码、迁移 `0001～0020`、`README.md`、`docs/architecture.md`。
- Confidence/Importance 分离、Fact/Evidence、Provenance 和来源合规边界：ADR-0005～0011。
- Phase 11/12/13/14/15/16 已实现：Stage Artifact、EditionSpec、输入快照重放、Profile/Prompt/模板注册表与多渲染、Story 分类 + Editorial Context + 可解释排序 + 人工 review、转会 Claim 账本与概率快照、信源候选发现 + 健康度/可靠度、比赛/国脚结构化数据（ADR-0012～0016 Accepted）；当前仍处于 Phase 10 影子运行观察待执行状态：`ROADMAP.md`、`docs/operations/runbook.md`。

### 规划决策

- 暂无 Proposed ADR；Phase 17 启动时按需新增。

### 待确认

- 本文第 22 节中的产品、数据 Provider、公开展示和渠道决策。

下一步阅读：`ROADMAP.md` 查看实施顺序，`docs/adr/README.md` 查看决策状态，`docs/onboarding/05-storage-and-contracts.md` 查看当前表与规划表的边界。
