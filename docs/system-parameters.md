# 系统参数与自我进化机制说明

2026-12-22 新增 `wechat.draft_first`（缺省关闭，当前开启）、`wechat.pending_review_prefix`（默认【待复核】）及 `ai-models.yaml.review_additional_fallbacks`（第一备用之后的连接名列表，缺省为空，最多三个）。内容待复核稿只能在自动修订和仅草稿模式下保留，严禁程序正式发布。见 [ADR-0032](adr/0032-draft-first.md)。

2026-12-05：`ai-models.yaml.review_fallback_connection` 指定备用审稿连接，null关闭、`$default`使用默认API。`wechat.recovery_enabled` 默认true；`recovery_delays_seconds` 默认[60,180,600]，表示失败后的三次补推等待秒数；`reconciliation_grace_seconds` 默认60。次数和等待时间持久化，Web Worker执行，接口权限/白名单问题不会被重试绕过。

2026-11-05：`editorial.coverage`控制事件选稿开关、历史天数、Prompt、体裁栏目映射和新进展保护词；当前启用、回看7天，综合Profile v4、polish v6。仅新稿生效，显式旧快照重放保持原内容。选稿计划与历史依据另存快照，详见[ADR-0025](adr/0025-event-coverage-and-byline.md)。

> 面向“想了解系统怎么运转、规则在哪、能不能自动进化”的读者。更新日期 2026-11-05（版本 0.11.0，迁移 0020）。

## 1. 一句话总览

系统是一条“确定性流水线 + 受约束 LLM + 反馈闭环”的新闻生产链：**静态规则与权重全部放在 Git 管理的 YAML 配置里；运行数据与规则版本快照放进 SQLite；每次运行把“用了哪份配置、哪个规则版本”写进数据库，保证可复现、可回放。目前只有“可靠度/健康度/上下文信号”是自动计算的反馈，静态权重仍是人工校准的初值。**

## 2. 参数在哪里维护？

| 配置文件 | 用途 | 主要参数 | 谁在用（环节） |
| --- | --- | --- | --- |
| `config/app.yaml` | 运行骨架 | 默认俱乐部、时区、每日运行时间、采集回看窗口 | 所有命令 |
| `config/clubs.yaml` | 俱乐部字典 | 名称/联赛/时区/输出语言/别名 | 采集、编辑、渲染 |
| `config/sources.yaml` | 信源 | 类型/URL/角色(authority 等)/优先级/启用状态 | collect、官方来源判断、排序 |
| `config/reporters.yaml` | 记者字典 | 别名/主题/可靠度占位 | provenance、可靠度 |
| `config/normalization.yaml` | 规范化 | tracking 参数黑名单、Unicode/空白规则、`rules_version` | normalize/dedupe |
| `config/clustering.yaml` | 聚类 | 标题相似度0.90、共享词3、24小时跨度、同源模糊合并开关、过期天数 | stories |
| `config/scoring.yaml` | 评分 | Confidence权重、媒体publisher_confidence（当前0.60）、Importance权重、发布阈值、`rules_version` | score |
| `config/classification.yaml` | 分类 | 类别关键词(中英意)、球队范围关键词 | classify |
| `config/contexts.yaml` | 情境 | 各 Context 默认权重、story 密度信号、强情境阈值、`regular_day` 兜底 | context |
| `config/ranking.yaml` | 排序 | P0～HOLD 层级、8 项分项权重、强规则、球队范围权重 | rank |
| `config/editorial.yaml` | 编辑策略 | primary_subject_only、Profile、require_all_modules、模块容量（null不限、0禁用）、分类映射、模板主题 | compose/render |
| `config/prompts.yaml` | Prompt 注册表 | `polish.zh.v1`、`coverage.plan.v1`、`calibration.propose.v1` | edit/事件选稿/校准 |
| `config/coverage.yaml`（可选） | 事件选稿 | 开关、历史天数、体裁栏目与新进展保护词；合入 editorial.coverage | 新稿生成入口 |
| `config/ai.yaml` | 默认 AI 后端 | provider、模型(deepseek-chat)、温度、max_tokens、key 环境变量 | edit、事件选稿、校准、公众号审稿 |
| `config/ai-models.yaml` | 模型连接与任务分配 | 连接复用、翻译/主审稿/备用审稿各自选模、输出预算、审核模式 | edit、归并稿写作、wechat |
| `config/transfers.yaml` | 转会 | Claim 关键词、阶段映射、概率模型(阶段基准/来源加成/冲突惩罚) | transfer |
| `config/reliability.yaml` | 可靠度 | 先验 α/β、窗口、最小样本、Outcome 权重 | reliability |
| `config/match.yaml` | 比赛 | 开球前后窗口、pre/matchday/post 权重 | context(match 信号) |
| `config/wechat.yaml` | 公众号草稿 | 密钥环境变量、模板路径、issue 元信息、auto_push、publish_mode（正式发布闸门）、card 分享标题/简介策略、默认作者/回退简介/评论 | wechat |
| `config/quality.yaml` | 质量门槛 | 影子运行天数、五项目标 | evaluate/quality |

**当前实现**：主要编辑政策和权重在 YAML（Git 管理、可 diff、可回滚）；数据库保存使用版本、快照字段与结果。公众号标题/正文两档字号现位于 `wechat.typography`，测试外部标题前缀是 `draft_title_prefix`。静态参数尚未 100% 配置化：事实规则正则、部分排序启发式系数/词表及正文段落 CSS 仍在代码或 HTML 模板中。针对性调整时须结合 [运行机制与调整指南](onboarding/09-system-operation-and-adjustment-guide.md) 和 [CodeGraph](codegraph/README.md) 查实际入口。

## 3. 更新方式：人工改配置，系统记版本

Web 内容工作台已可查看当日分项贡献与强规则，并记录提升/降权/隐藏/换栏目/恢复自动；这些是有日期范围的人工记录，不会修改静态权重。调整后重算，再用原输入快照生成独立调整版。配置中心仍只读，权重、Prompt 和信源启用尚不能直接在页面保存。操作与后续受控配置编辑见 [产品计划](design/editorial-workbench-product-plan.md)。

- 修改 YAML 后，下次加载得到的全量配置 hash（`config_hash`）即变化；Git 提交用于审阅与保留版本，不是使参数生效的必要步骤。
- 受控实验写回：`club-news experiment run/decide --write-back` 由人裁决后把胜者权重写回 `config/ranking.yaml`（原文件备份 `.bak-<id>`，需人工 review 并提交）。
- 每个带规则的配置都有 `rules_version`；产出表（decisions/classifications/contexts/rank/transfer/reliability）写入对应的 `rules_version`。
- 每次运行在 `job_runs.config_hash` 记录所用配置；`execution-report.json` 与 `progress.json` 记录阶段状态。
- **没有“自动更新静态权重”的机制**（这是有意为之：权重必须先经人工标注/评测校准）。**自动反馈只有三类**：
  - 可靠度：由 Claim Outcome 自动计算（Beta 更新），但需要人工先录入 Outcome。
  - 健康度：由 source_runs 自动计算。
  - Context 权重：由 Story 密度、赛程、征召自动计算（信号驱动，非静态）。
- “自动计算”不代表自动定时执行：health/reliability 需显式调用；主 run 内执行 Context。系统尚无内置每日调度器。
- 更新日志：Git 提交历史即参数变更日志（本仓库提交均为中文说明）；建议以后把“改了什么参数、为什么、影响哪些阶段”写进提交说明。

## 4. 各环节：输入 → 输出 → 用到的参数

| 环节 | 输入 | 输出 | 使用的参数（配置来源） |
| --- | --- | --- | --- |
| collect | SourceConfig、时间窗 | NewsItem、RetrievedArtifact | sources、app(job.lookback) |
| normalize | 原始文章 | 规范化 URL/时间/正文/hash | normalization |
| dedupe | 规范化文章 | DedupCandidate | normalization.rules_version |
| provenance | 文章+记者字典 | ProvenanceEdge(publisher/origin/reporter) | reporters |
| stories | 文章+出处 | Story/StoryMember | clustering(阈值/token/过期) |
| facts | Story 材料 | Fact/Evidence/冲突组 | 规则正则(代码)+AI(受限) |
| score | Story/Fact/出处 | StoryDecision(confidence/importance/层级) | scoring(权重+阈值+authority 角色) |
| classify | Story 材料 | StoryClassification(类别/球队范围) | classification(关键词) |
| context | 分类、赛程、征召、人工覆盖 | EditorialContext(权重+证据) | contexts+match+人工 override |
| rank | 决策+Context+Review | RankDecision(层级/分项/强规则命中) | ranking(8 项权重+强规则) |
| edit | 选中 Story+Fact | 中文标题/正文 | ai(模型/温度/budget)+prompts(system prompt) |
| compose | 输入快照+Profile+Rank | EditionSpec | editorial(Profile/模块容量) |
| render | EditionSpec+模板 | Markdown/HTML+manifest | editorial(模板主题) |
| experiment | 同一输入快照+base/variant 两套权重 | ExperimentRun+两份 Edition | ranking(权重)+`--override` 覆盖 |
| report/cards | 决策 | 旧日报+卡片(兼容) | editorial 默认 Profile |
| transfer | 转会类 Story | TransferCase/Claim/概率快照 | transfers(关键词/阶段/概率) |
| reliability | Claim Outcome | ReliabilitySnapshot | reliability(先验/窗口/权重) |
| discovery/health | 文章外链/source_runs | Candidate/HealthSnapshot | 代码规则+reliability 相关 |
| match | 录入的赛程/征召 | Fixture/Lineup/Callup+Context 信号 | match(窗口/权重) |
| wechat | EditionSpec+wechat 配置 | 公众号草稿 media_id + 预览 HTML | wechat(模板/封面/auto_push) |

## 5. 参数是固定还是动态？

| 类型 | 例子 | 说明 |
| --- | --- | --- |
| 固定(静态 YAML) | 评分权重、排序 8 项权重、聚类阈值、分类关键词、模板主题 | 人工维护，git 版本化，未经校准不自动变 |
| 半动态(信号计算) | Context 权重、Source 健康度、可靠度估计 | 由数据自动算出，但公式/先验来自配置 |
| 动态(运行期) | AI 翻译结果、Claim 抽取、概率快照、Edition 内容 | 每次运行生成，存 DB/产物 |
| 待校准 | 排序权重、概率模型、可靠度先验 | 需要人工标注集/Outcome 积累后批准 |

## 6. 使用效果（截至 2026-08-11 的业务实测）

- 全量 `run` 14 节点全部成功；采集两源稳定；edit 用 `deepseek-chat` 19/19 篇翻译成功(约 54s)。
- 当日 Context 自动命中：transfer_window 0.80、pre_match 0.70(赛程)、matchday 0.60、international_break 0.60(征召) 等。
- 单日 Gold Set 评测 Recall/Precision 100%，但**只有 1 天样本**，五项配置化门槛及人工审核时长需 7～14 天影子运行验证；排序/概率/可靠度权重均为初值。

## 7. 如何“自我进化”？现有与建议

已具备的反馈闭环：

- 可靠度（Reporter/Organization）→ 未来可反哺排序/限流；
- 健康度 → 未来可驱动抓取降级；
- Claim Outcome → 概率模型校准数据；
- 人工 ReviewAction → 排序偏差的标注来源；
- 评测 Gold Set → 质量门槛的验收依据。

已实现的演进能力（2026-08-11）：

1. **实验模式（已实现）**：`club-news experiment run --override "ranking.weights.base_importance=0.30,..."` 用同一输入快照产出 base/variant 两份 Edition；`experiment decide --winner base|variant [--write-back]` 记录人工裁决并把胜者权重写回 `config/ranking.yaml`（带 `.bak-<id>` 备份，不自动提交）。这已把“人工校准”变成“受控实验”。

已实现的扩展（2026-08-11）：

- **自动对比报告**：`experiment run` 自动生成 `outputs/<date>/<club>/experiments/<id>/comparison.md`（含模块/条目/头条对比、仅 variant/仅 base/顺序变化差异与人工裁决表单）；`experiment report` 可随时重新生成。

已实现的扩展（2026-08-23）：

- **编辑策略校准（LLM 提案，不自动应用）**：`club-news calibrate collect` 采集人工纠偏信号/待观察言论，`calibrate propose` 让 LLM 生成经确定性校验的分类/权重调整提案；review 后手工改 YAML，或转 `experiment run --override` 做 A/B 再裁决写回（ADR-0019）。

建议的后续演进方向（按可玩性/价值排序）：

1. **实验模式扩展**：支持 contexts/transfers 等更多参数覆盖。
2. **自动校准报告**：每天把 ReviewAction/评测/可靠度变化汇总成 `self-report.md`（哪些参数命中、偏差方向），人工只做批准。
3. **“编辑智能体”自检**：LLM 对 Edition 做质检（事实引用、来源限定、标题真实性），输出问题清单，不直接改稿；质量门禁通过才进草稿。
4. **异常自愈建议**：健康度下降/Context 反常/可信源缺位时，系统给出可操作建议（重试、降级、人工介入），由人执行。
5. **多智能体编排**：采集/编辑/质检/发布各一个受限 Agent，共享同一份事实账本与 EditionSpec，避免各自为政。

**边界**：任何“自动改权重/自动发布”都必须先过标注集与 ADR 决策门；LLM 只做受约束生成与质检，不能单独决定事实与发布。

### 微信分享内容参数

`wechat.card.include_date` 控制外部标题是否带业务日期（默认 false，正文仍保留）；`title_max_items/digest_max_items` 控制标题/简介选取的重点数（2/3），`title_max_chars/digest_max_chars` 控制总长度（64/120），`item_max_chars` 控制单条要点长度（36）。`confirmed_labels` 兼容旧配置保留，已不控制对外展示；`certainty_label` 留在后台，标题/简介不自动添加方括号标签，新闻原有的报道归属和不确定措辞保留（2026-10-28 调整）。`defaults.digest` 仅为无可用标题时的回退。

## 2026-10-30 选稿一致性

完整run的输入是实际抓取ID集合，含幂等命中。综合Profile v2要求列全栏目、null不限量；专题版仍可按栏目和容量筛选，每条排除必须能在selection.json/运行content-coverage审计中解释。聚类阈值与媒体分值仍是人工策略，参见[ADR-0021](adr/0021-content-selection-consistency.md)。

头条门槛位于editorial.headline_min_confidence（0.90）和headline_required_keywords（当前俱乐部中文/英文别名）。比赛日结果优先同样执行门槛，防止其他球队赛果或单媒体内容覆盖本俱乐部头条。

## 2026-10-31 主体范围与正文图片

`config/editorial.yaml` 的 `primary_subject_only: true` 要求以当前配置俱乐部为主体。泛联赛/足协、对手自身事务和仅有德比背景的内容排除; 当前成员、梯队及原文明示关系的外租球员表现可保留。综合 Profile 为 v3, `polish.zh.v1` 为版本4。中文编辑返回 `club_relevance`; Python按材料索引映射URL, 保存准入、关系和理由。置信度与主题资格分开计算。

缺少有效主体判断时不进入日报/Edition/默认可发布列表; 自动推送遇到 `scope_unreviewed_count > 0` 记 `SKIPPED scope_review_incomplete`。逐条依据见 `content-coverage-<run-id>.json`, 不把审核失败当成正常排除。

官网正文图集由 `NewsItem.data.body_media` 经输入快照冻结到 `EditionModule.render_hints.body_media`。唯一日期对应到中文段落; 无可靠对应时保留源顺序放文末。有图集时不重复放单张封面。正文图必须全部上传成功才建稿, 不受可选封面内嵌上传开关影响。详见[ADR-0022](adr/0022-club-scope-and-body-media.md)。
