# UI 管理控制台整改方案

- 文档状态：`Implemented baseline`；后续增强项仍按章节标注为规划
- 方案版本：`1.0`
- 基线版本：`inter-news 0.11.0`、Alembic `0019`
- 编制日期：`2026-08-13`
- 适用范围：现有 Phase 1～16 能力的可视化、操作化与审计化；Phase 17 发布能力只预留边界

> 负责人已批准并完成本地控制台首版集成。本文保留最初整改目标和后续差距说明。2026-10-04 核查：公众号草稿与人工发布切片已追加实现（迁移 0020、ADR-0018/0020），草稿防重复和发布状态/恢复已修，真实草稿上传/回读/复推通过；手机样式复核、续跑绑定与真实正式发布验收尚未完成。配置草稿、多用户远程访问、分布式 Worker、音视频和全自动正式发布仍规划。原整改章节的阶段非范围不撤销后续公众号 ADR；当前任务见 [项目进展](../project-status.md)。

## 0. 0.11.0 实施结果

| 范围 | 状态 | 说明 |
| --- | --- | --- |
| 49 个操作能力映射（44 个原有 + wechat 5 个；`wechat get`/`calibrate` 仅 CLI，`wechat publish` 需 `publish_mode: manual`） | 已实现 | 命令能力由白名单注册表提供；只读命令由对应资源页覆盖，写命令进入操作队列 |
| 14 节点可视化契约 | 已实现 | 显示输入类型、输出类型、配置区、运行状态、耗时和副作用；历史未记录数据不反推 |
| FastAPI 查询层 | 已实现 | 总览、Run/Story/Edition/Artifact、Source、Transfer、Match、Quality、Config、Runtime、Operation |
| React 管理控制台 | 已实现 | Vite 静态 SPA，由 `club-news web` 同源托管 |
| 持久化任务与审计 | 已实现 | 迁移 0019：OperationRequest/Event/Audit；单 Worker、幂等、重启恢复、SSE |
| 本地安全边界 | 已实现 | 回环监听、白名单 operation、RBAC、脱敏配置、Artifact 根目录校验 |
| `club_id` 输出路径 | 已修复 | run 进度、卡片和执行报告不再硬编码 `inter` |
| required Source / report-cards | 尚未关闭 | 列入 Phase 10 业务收尾；dry-run 已隔离输出并跳过微信 |
| 配置 Draft/发布、远程认证 | 未实现 | YAML 只读；远程访问禁用，后续需独立决策 |
| Phase 17 公众号切片 | 后续已追加代码，待真实账号验收 | 草稿与人工发布已有接口；其他渠道和全自动正式发布仍规划 |

## 1. 整改结论与当前落地形态

本项目不应把 UI 做成“在网页里拼 CLI 参数并解析终端输出”，而应建设一个面向编辑、运营和运维的控制台：CLI 与 Web API 共同调用同一套应用服务，所有长任务通过受控后台执行，所有节点通过统一契约暴露输入、输出、参数、版本、日志、指标和证据链。

0.11.0 已按以下形态落地；标明“后续”的能力仍未实现：

1. 保留当前模块化单体、SQLite、YAML 与 `outputs/`，第一阶段不引入 PostgreSQL、Redis、消息队列或分布式 Worker。
2. 后端已增加查询/操作服务与 Web API 适配器，直接复用现有 pipeline/application 函数；CLI 保持兼容，尚未完成所有命令的统一 Command Service 抽取。
3. 已增加基于 SQLite 的持久化操作队列与进程内单 Worker，避免 HTTP 请求直接承载 30～120 秒任务。
4. 前端已采用 React/TypeScript/Vite SPA，围绕“运行监控、内容审阅、证据追踪、Edition 预览、只读配置、质量实验”组织页面。
5. 已开放白名单可重算操作与现有人工动作；配置发布、远程协作和真实发布仍后续评审。高风险操作受权限、确认、幂等和审计约束。
6. UI 首个业务目标应服务 Phase 10 影子运行：降低每日检查 SourceRun、节点结果、事实证据、人工评测和排序调整的成本，而不是提前实现 Phase 17 发布。

## 2. 现状基线与整改原因

### 2.1 已确认能力

- 当前 Typer CLI 暴露 52 个业务叶子命令（44 原有 + wechat 6 + calibrate 2），加 `web` 启动入口共 53 个，覆盖现有业务能力。
- `run` 固定编排 14 个节点：`collect → normalize → dedupe → provenance → stories → facts → score → classify → context → rank → edit → report → cards → wechat`。
- 当前 SQLite 已迁移至 `0020`，共 45 张表，除原有业务表外新增 `operation_requests/operation_events/audit_events/publication_records`。
- 静态参数由 18 份 YAML 管理，Pydantic 已提供字段类型、范围和跨文件引用校验，可作为 UI 表单 Schema 的主要来源。
- `input_snapshots`、`stage_artifacts`、`stage_artifact_inputs`、EditionSpec 和 RenderArtifact 已具备部分输入快照与产物追踪基础。
- `progress.json`、`execution-report.json`、Edition `manifest.json` 和数据库运行表已经提供一部分可观测数据。

### 2.2 当前不适合直接套 UI 的问题

| 优先级 | 现状问题 | 对 UI 的影响 | 整改方向 |
| --- | --- | --- | --- |
| 部分关闭 | CLI 仍包含配置加载、迁移、Session、Job/Stage 编排 | Web 已直接复用现有业务函数且不解析 CLI 文本；全面 Command Service 抽取仍待后续 | 保持契约测试，逐步收敛应用服务 |
| P0 | 只有部分独立命令创建 `job_runs/stage_runs` | UI 无法统一展示谁在何时执行了什么 | 所有有副作用操作统一进入 Operation/Job 审计 |
| 已关闭（0.11.0+） | runner 的 `STAGES` 仍是执行顺序数组 | Web 已以 14 个 `StageCapability` 暴露输入、输出、配置区和副作用 | runner 与 Web 注册表仍需契约测试防漂移 |
| P0 | 当前 `stage_runs.stats` 多数只有耗时或简单计数 | 节点详情页无法解释输入、输出、跳过、警告和版本 | 扩展阶段运行契约与 Artifact 记录 |
| 已关闭（Operation） | runner 进度仍写 `progress.json` 快照 | `OperationEvent` 已追加写并由 SSE 回放；节点内细粒度事件仍有限 | 后续统一两类进度通道 |
| 部分关闭 | all-failed/partial 已传播；required Source 与续跑健康度仍缺失 | 续跑可能绕过采集失败降级 | 收口健康度与本次 Edition 绑定 |
| 已关闭（2026-10-03） | dry-run 已隔离文件并跳过微信 | 仍有采集 HTTP/LLM 调用 | 清楚区分运行预演与本地预览 |
| 部分关闭 | 独立 `report` 与 `run` 的 report 均产出默认 Edition，但随后 `cards` 仍重复渲染 | 存在重复工作 | 明确 report/compose/render/cards 契约 |
| 已关闭（0.11.0） | `outputs/<date>/inter/` 与进度/报告路径曾存在 `inter` 硬编码 | 多俱乐部切换时 UI 定位错误 | run 进度、卡片和执行报告已改为 `club_id` 与受控路径解析 |
| 已关闭（本地模式） | 原系统没有身份、角色和统一审计 | 已实现请求头身份、五级 RBAC 与 `audit_events`；仅适用于回环单用户审计 | 远程访问前必须换成真实认证 |
| 已关闭（0.11.0） | Manifest 绝对路径可能造成任意文件读取 | 只通过 Artifact ID 和 `outputs` 根目录白名单提供文件 | 保持路径穿越测试 |
| P1 | YAML 目前基本只读，只有实验权重写回带备份 | “配置中心”缺少草稿、差异、校验、发布和回滚 | 增加配置草稿/修订服务，YAML 仍是事实源 |
| 已关闭（0.11.0） | 原字段名关键词脱敏会误判 `min_shared_tokens/max_tokens` | 当前脱敏逻辑已修正并有测试 | 后续继续向显式敏感元数据收敛 |
| 部分关闭 | Query Repository 原来只覆盖少量运行写入 | `ConsoleService` 已提供分页 Run/Story 与各业务聚合查询；统一过滤/Problem Details 仍待补齐 | 扩充稳定 DTO 与列表契约 |
| P1 | 历史 StageArtifact 只覆盖部分稳定产物 | 14 节点无法全部展示固定输入/输出 | 分阶段扩展 Artifact 类型和引用关系 |

### 2.3 原方案边界与当前剩余非范围

- 原方案梳理阶段不直接实现代码；0.11.0 随后已经实现 Web API、前端、Worker、迁移 0019 和 `club-news web`。
- 不改变当前评分、排序、概率或可靠度算法。
- 不自动提交或推送 Git，不替代 YAML 的静态配置事实源。
- 不开放任意 Shell、SQL、文件路径或 Python 函数调用。
- 不提前实现公众号、音频、视频、自动发布和外部账号授权。
- 不把历史缺失的输入/指标推测成已有记录；UI 应显示“当时未记录”。

## 3. 产品定位、用户与权限

### 3.1 产品定位

控制台面向三个核心任务：

1. 运营：当前业务日是否采集完整、流水线是否健康、哪里需要重跑。
2. 编辑：某条内容从原文、出处、Story、Fact、评分到 Edition 的链路是否可靠，如何进行可审计调整。
3. 配置治理：当前使用了什么规则，修改后影响什么，如何验证、实验、发布和回滚。

### 3.2 推荐角色

| 角色 | 主要权限 |
| --- | --- |
| Viewer | 查看运行、数据、证据、Edition、配置有效值和质量指标 |
| Operator | 启动/重试允许的节点，执行 source test、health、reliability、discovery scan |
| Editor | Viewer + review、Context 覆盖、Claim Outcome、Gold Set 评测 |
| ConfigAdmin | 创建配置草稿、验证、批准写回 YAML、执行实验胜者写回 |
| SystemAdmin | 数据库迁移、锁处理、用户/角色、系统设置 |
| Publisher | Phase 17 预留；当前不得授予真实发布能力 |

第一阶段默认只监听回环地址。单用户本地模式可使用固定 `local-admin` 身份，但仍必须记录 actor；远程访问必须先启用真实认证、CSRF/会话保护和最小权限。

## 4. 信息架构

```mermaid
flowchart TD
  HOME["总览驾驶舱"]
  RUNS["运行与流水线"]
  CONTENT["内容工作台"]
  EDITIONS["Edition 与产物"]
  SOURCES["信源与发现"]
  TRANSFER["转会情报"]
  MATCH["比赛与国家队"]
  QUALITY["质量与实验"]
  CONFIG["配置中心"]
  OPS["系统运维与审计"]

  HOME --> RUNS
  RUNS --> CONTENT
  CONTENT --> EDITIONS
  SOURCES --> RUNS
  TRANSFER --> CONTENT
  MATCH --> CONTENT
  QUALITY --> CONFIG
  CONFIG --> RUNS
  OPS --> RUNS
```

### 4.1 总览驾驶舱

默认聚焦“今日 + 当前俱乐部”，展示：

- 最新 Job 状态、当前节点、运行耗时、锁、配置 hash。
- 各 SourceRun 成功/失败、抓取数、新鲜度和健康度。
- 14 节点状态条，失败、降级、警告和可重试入口。
- 今日 NewsItem、Story、Fact、可发布 Decision、Rank、Edition 和 Render 数量。
- 质量门槛、近期评测趋势、人工审核待办。
- 当前 Context 权重、活跃比赛/征召、转会 Case 摘要。
- 明确的风险横幅：required Source 未实现、dry-run 仍调用采集/LLM、排序/概率仍待校准等。

### 4.2 运行与流水线

#### 运行列表

- 按俱乐部、日期、trigger、状态、配置 hash、时间范围筛选。
- 区分 `queued/running/success/partial_success/degraded/failed/cancelled`。
- 显示触发来源、操作者、幂等键、起止时间、警告数和错误摘要。

#### 运行详情

采用“DAG + 时间线 + 详情抽屉”布局：

- DAG 节点用颜色表示状态，用角标表示输入/输出数量和警告。
- 点击任一节点固定展示五个页签：`契约`、`输入`、`输出`、`参数与版本`、`日志与错误`。
- 输入/输出不是只展示 JSON：同时提供计数、表格、样本、差异和上/下游链接。
- “从此节点重跑”只有在输入快照兼容、锁可用、权限允许时才启用。
- 每次重跑生成新 Operation/Job，不覆盖原执行历史。

#### 节点详情通用字段

| 类别 | 字段 |
| --- | --- |
| 身份 | stage_id、contract_version、job_run_id、stage_run_id、attempt |
| 范围 | club_id、business_date、story/edition 范围、as_of |
| 输入 | input_snapshot/artifact refs、输入计数、选择原因 |
| 参数 | 运行参数、rules/config/prompt/provider/template 版本 |
| 输出 | output artifact refs、创建/更新/跳过/失败计数 |
| 运行 | 状态、起止时间、耗时、heartbeat、worker |
| 副作用 | DB、文件、网络、LLM、外部 API 标签 |
| 诊断 | warnings、error_category、error_message、可重试建议 |

### 4.3 内容工作台

内容工作台使用可追溯主链路，而不是按数据库表孤立展示：

```mermaid
flowchart LR
  NI["NewsItem / 原文"] --> PE["Provenance / 出处"]
  PE --> ST["Story / 事件"]
  ST --> FA["Fact / Evidence / 冲突"]
  FA --> SD["Confidence / Importance"]
  SD --> CL["Classification / Context / Rank"]
  CL --> ED["中文编辑"]
  ED --> EI["Edition Item"]
  EI --> RA["Render Artifact"]
```

当前已落地页面/视图：

- NewsItem 列表/详情：原始与规范化字段对照、响应证据摘要、原始 URL、发布时间、hash。
- Duplicate 候选：左右对比、命中理由、规则版本；当前只读，不增加未设计的合并动作。
- Provenance 图：Publisher、Origin、Reporter 关系和证据片段，独立 origin 数单独显示。
- Story 详情：成员文章、生命周期、Delta、中文编辑状态、分类和人工动作。
- Fact 账本：Fact 状态、支持/反驳/提及证据、冲突组和 URL；无证据 Fact 明显告警。
- Decision/Rank：Confidence 与 Importance 分开，分项条形图、强规则命中、Context 贡献、最终 Tier/Module/Position。
- 编辑审阅：原文/事实/中文稿三栏对照；首期只开放现有 `review` 动作，不新增无审计的直接改 Fact/Story 能力。

### 4.4 Edition 与产物

- 输入快照列表：items、as_of、source_run、content hash、上下游 DAG。
- Edition 列表：日期、Profile、版本、快照、Context、状态、内容 hash。
- Edition 详情：模块树、条目顺序、Fact/Source 引用、与另一 Edition 的差异。
- Render 中心：模板/格式选择、Markdown 源码、HTML 沙箱预览、Manifest、文件 hash、下载。
- A/B 实验列表与操作入口已落地；完整 base/variant 可视化 Diff 仍由比较报告承载，裁决与写回保持受控能力。
- 旧 `daily_reports` 放入“兼容产物”区域，不与 EditionSpec 混为同一种对象。

### 4.5 其他业务中心

- 信源与发现：Source 配置只读视图、source test、SourceRun 历史、健康度趋势、Candidate、Dossier 证据和审批状态。
- 转会情报：Case 时间线、Claim 原文、origin 合并、Evidence、Outcome、概率快照和分项。
- 比赛与国家队：赛程日历、Fixture 详情、阵容录入、出场、阵容归属、征召与 Context 信号。
- 质量与实验：每日 Gold Set 表单、质量门槛趋势、审核调整率、实验列表/对比/裁决。
- 系统运维：DB revision、锁、操作队列、Worker 健康、配置 hash、Artifact 清单、审计日志。

## 5. 原 13 个节点的可视化规格（公众号节点已追加）

当前共有 14 个节点；本节保留原 13 节点的整改设计，`wechat` 末节点已在能力注册表追加，精确契约以 `src/club_news/web/capabilities.py` 为准。

| 节点 | 当前主要输入 | 当前主要输出 | 参数/版本 | 推荐可视化 |
| --- | --- | --- | --- | --- |
| `collect` | Club、启用 Source、since/lookback、HTTP 策略 | `source_runs`、`news_items`、`retrieved_artifacts` | sources/app、配置 hash | Source 泳道、抓取数、耗时、HTTP/解析错误、新鲜度 |
| `normalize` | NewsItem 原始 URL/时间/正文 | NewsItem 规范化字段、body hash | normalization rules_version | 字段前后 Diff、规则命中、失败字段 |
| `dedupe` | 已规范化 NewsItem | `dedup_candidates` | normalization rules_version | 候选成对对比、canonical/body hash、命中原因 |
| `provenance` | NewsItem、Reporter 字典 | `provenance_edges` | reporters/config hash | Publisher→Origin→Reporter 关系图、证据片段、未知率 |
| `stories` | NewsItem、Provenance、聚类规则 | `stories`、`story_members`、生命周期 | clustering rules_version | 聚类树、成员相似度、时间轴、新建/更新/过期计数 |
| `facts` | Story 材料、NewsItem、Provider | `facts`、`fact_evidence`、冲突组 | Fact 规则、AI Provider/Prompt | Fact-Evidence 图、支持/反驳颜色、冲突分组、无来源告警 |
| `score` | Story、Fact、Provenance、authority Source | `story_decisions` | scoring rules_version | Confidence/Importance 双轴、发布层级、解释分项 |
| `classify` | Story 文本、authority Source | `story_classifications` | classification rules_version | 类别/球队范围标签、关键词证据、方法和置信度 |
| `context` | 日期、分类密度、Fixture、Callup、人工覆盖 | `editorial_contexts` | contexts + match rules_version | 0～1 权重条、信号时间线、自动/人工来源、失效时间 |
| `rank` | Decision、Classification、Context、Review、TransferCase | `rank_decisions` | ranking/editorial rules_version | 模块看板、Tier、拖动只生成 ReviewAction、8 项分解 |
| `edit` | 入选 Story、批准 Fact、材料、Prompt | Story `title_zh/body_zh/edit_status` | AI/Prompt/provider/target language | 原文/Fact/中文稿对照、失败归因、重试；成本数据有记录时再显示 |
| `report` | Story/Decision 或 Rank、日期 | 当前为旧 `daily_reports` 与 `daily-news.*`；独立命令另产 Edition | 兼容语义待统一 | 兼容产物预览、输入来源、条目数；显式标注 legacy |
| `cards` | DailyReport 数据、输出目录 | 卡片 HTML 文件 | Renderer 版本 | 卡片画廊、尺寸/数量/hash、重复渲染告警 |

节点 UI 必须显示“当前实际能力”和“目标契约”的差异。例如历史 `facts` StageRun 没有固定 input snapshot 时，界面应显示“输入未在该版本持久化”，不能根据当前数据库反推并冒充原输入。

## 6. 现有操作的 UI 覆盖

| 命令组 | 现有叶子命令 | UI 入口 | 操作等级 |
| --- | --- | --- | --- |
| Pipeline | `collect`、`normalize`、`dedupe`、`provenance`、`stories`、`facts`、`score`、`classify`、`context`、`rank`、`edit`、`report`、`run` | 运行与流水线 | 可重算写操作；后台执行 |
| Runtime | `progress`、`locks` | 总览/系统运维 | 只读；锁处理另行授权 |
| Quality | `evaluate`、`quality` | 质量与实验 | 评测写入 / 只读 |
| Edition | `compose`、`render`、`snapshots` | Edition 与产物 | 生成写操作 / 只读 |
| Editorial review | `review` | 内容工作台 | 人工审计写操作 |
| Transfer | `transfer`、`transfer-outcome` | 转会情报 | 计算写入 / 人工核验 |
| Reliability | `reliability`、`health` | 信源与发现 | 计算快照 / 只读 |
| Config | `config validate`、`config show` | 配置中心 | 只读；后续扩展草稿 |
| Database | `db status`、`db upgrade` | 系统运维 | 只读 / 高风险管理员操作 |
| Source | `source list`、`source test` | 信源与发现 | 只读 / 真实网络操作 |
| Discovery | `discovery scan`、`list`、`add`、`approve` | 信源与发现 | 扫描、人工提交、审批 |
| Match | `match add-fixture`、`add-lineup`、`add-callup`、`add-squad`、`list` | 比赛与国家队 | 结构化录入 / 只读 |
| Experiment | `experiment run`、`list`、`decide`、`report` | 质量与实验 | 后台生成、裁决、配置写回 |

0.11.0 的每个叶子操作已在能力清单中声明参数 Schema、权限、只读/写入类型、网络、后台执行和危险等级；写操作统一使用幂等键入队。Stage 的输入/输出类型由独立 14 节点注册表声明。UI 只渲染白名单能力，不接受任意命令字符串。

除 52 个业务 CLI 叶子命令外，仓库还存在未独立暴露的内部能力，例如 `cards` 节点、`add_appearance`、Artifact 保留清理和锁心跳/释放。整改时应逐项判断其产品语义：需要用户操作的能力进入白名单；纯内部维护函数继续隐藏。不能因为函数存在就自动在 UI 中生成按钮。

## 7. 已实现技术架构与后续边界

### 7.1 推荐技术选择

| 层 | 当前选择 | 说明 |
| --- | --- | --- |
| API | FastAPI + Pydantic | 与现有 Pydantic/SQLAlchemy/Python 类型体系一致，可生成 OpenAPI |
| Application | `ConsoleService` 查询/操作层 + 现有 Pipeline 函数 | API 不解析 CLI 文本；全面 Command Service 抽取仍可继续 |
| Worker | Web 进程内单线程 Worker + SQLite 持久化队列 | 适合当前单机规模，重启重排队，不提前引入 Redis |
| 实时更新 | SSE + 常规轮询回退 | 当前主要是单向进度推送，复杂度低于 WebSocket |
| Frontend | React + TypeScript + Vite | 适合复杂后台、类型化 API、DAG 与证据图交互 |
| UI 组件 | 自有 React/CSS 组件 | 当前未引入 Ant Design，保持依赖克制 |
| 图表/DAG | 原生 CSS/组件 | 当前以状态链、看板和简单趋势呈现；复杂交互图仍后续 |
| 数据 | SQLite + SQLAlchemy + Alembic | 保持当前部署形态；容量证据出现后再评估 PostgreSQL |
| 配置 | YAML + Pydantic JSON Schema + Git | 保持静态配置事实源与可 diff/回滚能力 |

React 19 + TypeScript + Vite 已在 0.11.0 落地；后端契约与应用服务不得依赖具体前端框架。

### 7.2 组件关系

```mermaid
flowchart LR
  UI["Browser / SPA"] -->|"REST + SSE"| API["Web API Adapter"]
  CLI["Typer CLI Adapter"] --> APP["Application Services"]
  API --> QUERY["Query Services"]
  API --> APP
  APP --> QUEUE["Operation Queue"]
  WORKER["Single Worker"] --> QUEUE
  WORKER --> STAGE["Stage Registry + Handlers"]
  STAGE --> DOMAIN["现有 Pipeline / Domain"]
  QUERY --> DB[("SQLite")]
  DOMAIN --> DB
  DOMAIN --> OUT["outputs/ Artifacts"]
  CONFIG["Git-managed YAML"] --> APP
  CONFIG --> STAGE
  WORKER --> EVENTS["Operation Events"]
  EVENTS --> DB
  API --> EVENTS
```

### 7.3 必须保持的边界

- API 路由不直接写 SQL、不直接操作 YAML、不直接调用外部 HTTP/LLM。
- CLI 不再复制 Session/Job/Stage 编排；只构造 Command 并格式化结果。
- Worker 只执行注册表中的 operation/stage ID，不接受 Shell 字符串。
- Query Service 只返回稳定 DTO，不把 SQLAlchemy Record 直接暴露给前端。
- Renderer 预览只消费 Edition/Artifact；前端模板不得补事实。
- 浏览器不读取本地绝对路径；所有文件通过 Artifact ID 访问。

## 8. 应用、节点与 API 契约

### 8.1 StageCapability 注册表

当前 `StageCapability` 已声明 `id/label/description/input_types/output_types/config_sections/side_effects/supports_resume/supports_retry`。下列仍是后续可扩展字段：

```text
id / label / description
input_schema / output_schema / parameter_schema
read_set / write_set / artifact_types
side_effects: database | files | network | llm | external_publish
permission / risk_level
supports_retry / supports_resume / supports_preview / supports_cancel
idempotency_strategy / failure_policy
handler
```

当前注册表用于 API `meta` 和 UI 节点说明；后续可进一步生成：

- CLI 参数校验的公共 Schema。
- 契约测试参数集。

### 8.2 OperationRequest

所有有副作用的 UI/API 请求先创建 OperationRequest：

```json
{
  "operation_id": "pipeline.run",
  "scope": {"club_id": "inter", "business_date": "2026-08-13"},
  "parameters": {"since_hours": 30, "resume_from": null},
  "base_config_hash": "...",
  "idempotency_key": "...",
  "reason": "daily shadow run"
}
```

返回 `202 Accepted` 与 operation ID。前端通过详情接口和 SSE 获取状态；执行结果引用 JobRun、StageRun、Edition 或 Artifact，而不是返回终端文本。

### 8.3 API 分区建议

| 分区 | 主要资源 |
| --- | --- |
| `/api/v1/meta` | capabilities、版本、配置 hash、DB revision、feature flags |
| `/api/v1/operations` | 创建、列表、详情、事件、允许时请求取消 |
| `/api/v1/runs` | Job/Stage/SourceRun、输入输出与诊断 |
| `/api/v1/content` | NewsItem、Duplicate、Provenance、Story、Fact、Decision、Classification、Rank |
| `/api/v1/editions` | Snapshot、Edition、Module、Item、RenderArtifact、Manifest、Diff |
| `/api/v1/editorial` | ReviewAction、Context override、Claim Outcome、Evaluation |
| `/api/v1/sources` | Source、test、Candidate、Dossier、Health、Reliability |
| `/api/v1/transfers` | Case、Claim、Evidence、Outcome、ProbabilitySnapshot |
| `/api/v1/matches` | Fixture、Lineup、Appearance、Squad、Callup |
| `/api/v1/experiments` | run、comparison、decision、write-back |
| `/api/v1/config` | schema、effective、draft、validate、diff、publish、revisions |
| `/api/v1/system` | locks、worker health、DB status、audit |

所有列表接口必须支持分页、排序、稳定筛选和总数；错误采用统一 Problem Details 风格，至少包含 `code/message/field_errors/request_id/retryable`。

### 8.4 并发与一致性

- 创建操作使用 `Idempotency-Key`，重复提交返回同一 Operation。
- 配置草稿、人工动作和实体更新使用 ETag/`If-Match` 或版本号防止覆盖。
- 现有 `job_locks` 继续保护同一俱乐部/日期完整流水线；新增操作锁要按资源范围定义。
- “取消”只表示请求安全停止；不支持中断的节点不得显示立即取消承诺。
- 重跑必须创建新运行并引用原 input snapshot；不得改写旧 StageRun。

## 9. 建议数据模型调整

前三张表已由迁移 0019 实现；其余仍为规划，实施时必须通过新的 Alembic 迁移和 ADR：

| 表/调整 | 用途 |
| --- | --- |
| `operation_requests`（已实现） | 持久化 UI/API 操作、参数、actor、幂等键、队列和结果引用 |
| `operation_events`（已实现） | 追加写状态、消息和结果事件，供 SSE/回放 |
| `audit_events`（已实现） | 统一记录操作、结果和 before/after 摘要 |
| `config_drafts` | 保存基于某个 config hash 的草稿、patch、校验结果和状态 |
| `config_revisions` | 保存发布后的文件 hash、操作者、来源、备份引用和 Git 状态 |
| 扩展 `stage_runs` | 增加 attempt、input/output refs、warnings、worker、参数快照等结构化字段 |
| 扩展 StageArtifact 类型 | 逐步覆盖 normalize/dedupe/provenance/story/fact/score/classify/context/rank/edit 等稳定输出 |

不建议把 `StageDefinition`、俱乐部、Source、Profile、Prompt 或模板复制成一套数据库可编辑主数据。静态定义继续来自代码契约和 Git 管理 YAML；数据库只保存草稿、运行时快照、审计与结果。

## 10. 配置中心整改

### 10.1 三种视图

1. Effective（已实现）：合并环境覆盖后的脱敏有效配置，只读。
2. Source（规划增强）：按 YAML 文件展示 Git 管理的原始配置。
3. Draft（规划增强）：基于指定 config hash 的编辑草稿，允许表单/YAML 双视图。

### 10.2 配置发布流程

```mermaid
flowchart LR
  CUR["当前配置 hash"] --> DRAFT["创建草稿"]
  DRAFT --> VALIDATE["字段 + 跨文件校验"]
  VALIDATE --> IMPACT["差异与影响节点"]
  IMPACT --> TEST["离线 fixture / A-B 实验"]
  TEST --> APPROVE["ConfigAdmin 确认"]
  APPROVE --> WRITE["原子写入 YAML + 备份"]
  WRITE --> VERIFY["重新加载校验"]
  VERIFY --> GIT["标记待 Git review/commit"]
```

### 10.3 关键规则

- Pydantic JSON Schema 生成基础表单；Source、Profile、Prompt、模板和分类映射使用带跨引用选择器的专用组件。
- 支持“表单模式 + 高级 YAML 模式”，两者必须经过同一后端校验。
- 显示字段范围、默认值、规则版本、被哪些节点消费，以及修改后的影响范围。
- 修改规则值时提示同步提升 `rules_version`；不能无痕覆盖旧配置。
- 发布使用临时目录全量校验后再原子替换，失败不改变当前配置。
- UI 不显示密钥值，只显示“环境变量名称、是否已配置、最后检查时间”。
- 脱敏改为显式字段敏感标记；普通参数中包含 `token` 字样不应自动隐藏。
- 第一阶段配置中心只读；草稿和发布在运行/审计能力稳定后开放。

## 11. 安全、合规与审计

### 11.1 操作安全

- operation ID、stage ID、模板、格式和路径全部白名单化。
- `source test`、collect、Discovery 等网络操作继续复用现有 SSRF、重定向、MIME、大小和超时限制。
- 数据库升级、配置写回、候选审批、Outcome、Context 覆盖、实验裁决必须记录 actor 和 reason。
- 需要二次确认的按钮显示真实副作用，不使用模糊的“运行”文案。
- 不提供任意 SQL 控制台、Shell 终端或本地文件浏览器。

### 11.2 内容安全

- 抓取正文在 UI 中按不可信文本展示，禁止作为 HTML 注入页面。
- Render HTML 使用隔离预览；不得在控制台主文档上下文执行产物脚本。
- 原文外链使用安全的新窗口策略，图片/视频必须遵守许可状态。
- 证据链中始终区分 Publisher、Origin 和 Reporter；转载数不得显示为独立来源数。

### 11.3 审计

审计事件至少包含：actor、角色、action、target、before/after、reason、request_id、operation_id、配置 hash、时间和结果。审计记录追加写，业务页面的“近期操作”只是视图，不替代审计表。

## 12. 分阶段实施计划

负责人已批准本地 UI 整改轨道并完成 0.11.0 基线。以下按当前状态记录已交付与剩余工作：

### UI-0：契约与语义收口（P0）

状态：部分完成。

- ADR-0017 已 Accepted，冻结本地 Web/API、后台队列、配置只读和身份边界。
- 已建立 48 操作能力清单与 14 节点 `StageCapability`，CLI 行为保持兼容。
- Web 写操作已统一进入 Operation/actor/参数审计；CLI 原生动作仍保留各自既有审计模型。
- `club_id` 路径、脱敏和安全 Artifact Resolver 已关闭；dry-run 已隔离输出并跳过微信；required Source/DEGRADED 与 report/cards 重复渲染仍未关闭。

剩余退出条件：统一 CLI/API Command Service 的范围与契约测试；关闭三项既有运行语义缺口。

### UI-1：只读可观测控制台

状态：基线已完成。

- Read-only API、OpenAPI、Run/Story 分页 Query。
- 总览、运行列表/详情、14 节点状态链、SourceRun 与统计摘要。
- Content 主链路查询与 Edition/Artifact 安全预览。
- 配置 Effective 只读页、质量趋势和系统状态；Source 原文件视图仍待增强。
- 历史缺失字段用“未记录”展示。

后续增强：统一 Problem Details、更多列表筛选/分页、节点事件和 Artifact 覆盖。

### UI-2：后台执行与重放

状态：基线已完成。

- `operation_requests/events`、单 Worker、SSE、幂等和资源锁。
- 允许 `run`、独立节点、source test、compose、render、health、reliability、experiment run。
- 风险分级、参数表单、执行前摘要、可重试/可恢复判断。
- 已可通过能力参数发起运行/节点/Edition 操作；可视化快照选择、从节点重跑向导和新旧运行 Diff 仍待增强。

已满足持久化、重启重排队与幂等提交；CLI/API 等价性需继续扩大契约测试覆盖。

### UI-3：编辑与人工审核工作台

状态：部分完成。

- ReviewAction、Context override、Claim Outcome、Candidate add/approve 和 Evaluation 已映射为白名单操作。
- Story/Fact/Evidence 详情、Rank 分项、Edition 模块和 RenderArtifact 已可查看。
- 专用三栏审阅、Edition 可视化 Diff、审核待办和并发版本控制仍待增强。

退出条件：人工调整率、审核耗时和原因可统计；UI 不允许绕过事实、来源和发布资格守卫。

### UI-4：配置治理与实验闭环

状态：Effective 配置只读与现有 A/B 操作已完成；Draft/发布治理未实现。

- Schema 表单、跨引用组件、YAML 高级模式。
- Draft、Diff、Impact、Validation、Revision、Rollback。
- A/B 参数选择器、自动对比、两段式裁决/写回。
- 标记 Git 未提交状态；不自动 commit/push。

退出条件：无效配置不会接管运行；发布失败可恢复；密钥不泄露；每次配置变化可追溯到批准人和差异。

### UI-5：远程协作与 Phase 17 接口（后续）

目标：在实际用户、权限、容量和合规证据支持下扩展。

- 多用户认证、细粒度权限、通知和审批队列。
- 公众号/音频/视频 Artifact 的制作与审核视图。
- PublicationRecord、更正/撤回和发布审计。
- 经容量证据批准后再评估 PostgreSQL、对象存储和分布式 Worker。

退出条件：以 Phase 17 ADR、渠道授权、素材许可、人工审核与撤回策略为准；不由本方案自动批准。

## 13. 优先级 Backlog

### P0：没有这些能力就不开放写操作

1. required Source、partial/degraded 状态聚合。
2. dry-run 文件副作用已隔离（2026-10-03），保持回归覆盖。
3. report/compose/render/cards 语义和重复渲染收口。
4. 扩大 CLI/API 共享 Application Service 与等价性契约测试。
5. 统一 Problem Details、分页/筛选和并发版本控制。

### P1：形成可用控制台

1. 可视化输入快照选择、从节点重跑与运行/Edition Diff。
2. 专用审核工作台、待办、原因统计和并发控制。
3. 更多节点 Artifact/事件覆盖与 Source 原文件视图。
4. UI E2E、SSE 断线重连和可访问性回归。

### P2：治理与协作增强

1. 配置 Draft/Diff/Impact/Revision/rollback。
2. 实验参数可视化与自动报告。
3. 多用户、远程部署、通知。
4. Phase 17 渠道生产和发布审批。

## 14. 测试与验收

以下是完整整改轨道的验收清单。0.11.0 已覆盖能力/节点契约、查询、Operation 幂等与恢复、Artifact 路径、脱敏、前端 lint/test/build 和本地浏览器冒烟；配置草稿、取消、复杂并发与完整 UI E2E 对应尚未实现的增强项。

### 14.1 后端

- StageDefinition/Operation capability Schema 契约测试。
- CLI 与 API 调用同一 Application Service 的等价性测试。
- Operation 幂等、锁、重启恢复、失败重试和取消边界测试。
- Query 分页、筛选、N+1 和 SQLite 并发测试。
- Artifact 路径穿越、越权、HTML 注入、SSRF 和敏感字段测试。
- 配置草稿全量校验、并发冲突、原子写回和失败回滚测试。
- 默认测试不得访问真实网络或真实 LLM。

### 14.2 前端

- 节点五页签、状态/风险/权限组合的组件测试。
- Story→Fact→Evidence→URL 和 Edition→Artifact 链路测试。
- SSE 断线重连、轮询回退、页面刷新后的运行恢复。
- 大列表分页、空状态、历史缺失字段和错误状态。
- HTML Render 沙箱、外链安全和无障碍基本检查。
- 关键流程 E2E：只读检查、运行、重跑、review、Outcome、评测、实验裁决、配置草稿。

### 14.3 总体验收标准

- 52 个叶子命令中有 49 个有 UI/API 能力映射（`wechat get`/`calibrate` 仅保留 CLI），未开放的操作有明确原因。
- 14 个 `run` 节点均能展示契约、输入、输出、参数/版本、日志/错误。
- 可从任一 Edition item 追溯到 Story、Fact/Evidence、NewsItem 和原始 URL。
- 完整运行的 Source 失败不会被 UI 隐藏在“成功”状态下。
- 相同输入快照、配置和规则经 CLI/API 得到一致业务结果。
- UI 不解析 CLI 文本、不接受任意命令/路径/SQL、不泄露密钥。
- 配置改变前可看到 Diff 与影响，改变后可审计、验证和恢复。
- UI 不绕过低可信头条守卫、Source Dossier、人工审核或未来发布闸门。

## 15. 已决策边界与待确认项

0.11.0 已决策：仅本机回环、单用户本地审计、React、配置只读、`db upgrade` 仅 SystemAdmin 能力、Phase 17 不随 UI 自动进入开发。仍需确认：

1. 是否需要局域网/公网或多人协作；如需要，必须先设计真实认证、会话/CSRF、TLS、权限与审计保留期。
2. 配置 Draft/Diff/发布/回滚的责任人与 Git 工作流。
3. 来源全文在 UI 的展示与留存是否满足各 Source 的 ToS/版权边界。
4. 哪些阶段允许安全取消，哪些只能等待完成或下次重跑。
5. Phase 17 的公众号、音视频、素材许可、审核与撤回策略。

## 16. 下一整改迭代建议

0.11.0 已完成首个纵切。下一迭代应优先解决状态可信度与验证缺口：

1. 解决 required Source/DEGRADED、续跑输入绑定与 report/cards 边界；dry-run 已隔离。
2. 为 CLI/API 等价性、Operation 恢复、SSE 重连和关键页面补足契约/E2E 测试。
3. 扩展 StageRun/Artifact 的输入引用、参数、计数、警告与事件覆盖。
4. 增加输入快照选择、从节点重跑与运行/Edition Diff。
5. 再评审配置 Draft/发布；未获批前继续保持只读。

该顺序直接服务 Phase 10：先让绿色状态可信，再提高操作效率。

## 17. 证据来源

### 已确认

- 当前能力与阶段边界：`README.md`、`ROADMAP.md`、`docs/architecture.md`、`docs/requirements-review.md`、`docs/EVOLUTION_PLAN.md`。
- 节点参数与运行方式：`src/club_news/cli.py`、`src/club_news/jobs/runner.py`、`docs/operations/runbook.md`。
- 配置字段与跨引用：`src/club_news/config/models.py`、`src/club_news/config/loader.py`、`config/*.yaml`。
- 运行、业务与 Artifact 表：`src/club_news/storage/models.py`、迁移 `0001～0020`。
- 进度与产物：`src/club_news/jobs/progress.py`、`src/club_news/pipeline/compose.py`、`src/club_news/pipeline/stage_artifact.py`、`outputs/` 样本。
- Web/API/前端实现：`src/club_news/web/`、`web/`、`pyproject.toml` 与迁移 `0019`（操作队列）和 `0020`（公众号发布记录）。

### 推断/建议

- 配置 Draft、多用户远程访问、复杂 DAG/证据图和 Phase 17 页面仍是建议，尚未批准实现。

### 当前最需人工优先校验

- Phase 10 是否按手册持续录入 7～14 天样本，以及 SourceRun 风险是否被每天人工核查。
- 配置写回、远程协作和历史全文展示的权限与合规边界。
