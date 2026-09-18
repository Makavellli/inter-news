# 系统参数与自我进化机制说明

> 面向“想了解系统怎么运转、规则在哪、能不能自动进化”的读者。更新日期 2026-09-06（版本 0.11.0，迁移 0020）。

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
| `config/clustering.yaml` | 聚类 | 标题相似度阈值 0.78、最少共享 token、过期天数 | stories |
| `config/scoring.yaml` | 评分 | Confidence 权重、Importance 权重、发布阈值、`rules_version` | score |
| `config/classification.yaml` | 分类 | 类别关键词(中英意)、球队范围关键词 | classify |
| `config/contexts.yaml` | 情境 | 各 Context 默认权重、story 密度信号、强情境阈值、`regular_day` 兜底 | context |
| `config/ranking.yaml` | 排序 | P0～HOLD 层级、8 项分项权重、强规则、球队范围权重 | rank |
| `config/editorial.yaml` | 编辑策略 | Profile 列表、模块注册表、分类→模块映射、模板主题 | compose/render |
| `config/prompts.yaml` | Prompt 注册表 | `polish.zh.v1`（用途/Schema/降级策略） | edit |
| `config/ai.yaml` | AI 后端 | provider、模型(deepseek-chat)、温度、max_tokens、key 环境变量 | edit |
| `config/transfers.yaml` | 转会 | Claim 关键词、阶段映射、概率模型(阶段基准/来源加成/冲突惩罚) | transfer |
| `config/reliability.yaml` | 可靠度 | 先验 α/β、窗口、最小样本、Outcome 权重 | reliability |
| `config/match.yaml` | 比赛 | 开球前后窗口、pre/matchday/post 权重 | context(match 信号) |
| `config/wechat.yaml` | 公众号草稿 | 密钥环境变量、模板路径、issue 元信息、auto_push、publish_mode（正式群发闸门）、默认作者/摘要/评论 | wechat |
| `config/quality.yaml` | 质量门槛 | 影子运行天数、五项目标 | evaluate/quality |

**结论**：静态参数 100% 在 YAML（Git 管理、可 diff、可回滚），数据库不存静态规则，只存“当时用了哪份规则”的快照字段与结果。

## 3. 更新方式：人工改配置，系统记版本

- 修改 YAML → `git commit` → 全量配置 hash（`config_hash`）变化。
- 受控实验写回：`club-news experiment run/decide --write-back` 由人裁决后把胜者权重写回 `config/ranking.yaml`（原文件备份 `.bak-<id>`，需人工 review 并提交）。
- 每个带规则的配置都有 `rules_version`；产出表（decisions/classifications/contexts/rank/transfer/reliability）写入对应的 `rules_version`。
- 每次运行在 `job_runs.config_hash` 记录所用配置；`execution-report.json` 与 `progress.json` 记录阶段状态。
- **没有“自动更新静态权重”的机制**（这是有意为之：权重必须先经人工标注/评测校准）。**自动反馈只有三类**：
  - 可靠度：由 Claim Outcome 自动计算（Beta 更新），但需要人工先录入 Outcome。
  - 健康度：由 source_runs 自动计算。
  - Context 权重：由 Story 密度、赛程、征召自动计算（信号驱动，非静态）。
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
