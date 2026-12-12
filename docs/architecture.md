# 系统架构

2026-12-05：草稿失败补偿复用 SQLite 操作队列和现有 Web Worker；共享推送入口保存不可变投递清单，原子抢占 draft/add，上传断连完整分页对账，两次缺失确认后才恢复上传；verifying→远端内容验收→pushed。审稿技术失败可使用已配置备用模型，过程和故障在控制台可见，无新服务及迁移。见[ADR-0027](adr/0027-wechat-delivery-recovery.md)。

2026-11-05：新稿生成入口在冻结原始候选后执行事件语义选稿，对照已推草稿归并重复战报/采访并识别跨期重复；结果另存不可变快照，兼容日报与Edition共同消费。compose/render本身保持冻结输入的确定性。署名和身份进入编辑输入与快照；新策略及回放边界见[ADR-0025](adr/0025-event-coverage-and-byline.md)。

截至2026-11-05，完整采编到草稿处理链、已确认规则及程序/语义/人工边界统一维护在[新闻采编到公众号草稿指南](onboarding/09-system-operation-and-adjustment-guide.md)；实际静态调用关系见[CodeGraph图谱](codegraph/README.md)。正文图集已冻结，单张图片、封面候选和部分时间/分类元信息仍回查数据库。

公众号默认 v4 模板以原 v2 Demo 为视觉基准：`build_draft_article` 按 `wechat.typography` 配置生成两档文字，模板装饰由 `wechat/assets/` 提供，预览嵌入素材，推送时上传微信图床。装饰文件 hash 参与草稿指纹，上传失败会停止创建草稿；测试前缀仅用于草稿外部标题。完整差异、同内容对照及手机待验项见 [公众号样式全量对比](wechat-style-comparison.md)。

手机截图显示表格列宽虽被 API 保留，实际布局仍使主题与序号分离；后续回读又删除 calc 宽度。当前 v4 的序号/主题使用相邻行内元素，分隔采用背景 PNG 细线与固定宽度中心遮罩。素材解析覆盖 img src/style url()，同样受模板目录、格式与 hash 限制。renderer 支持成对 `article divider` 注释标记，只在前 N-1 条输出条间装饰，末条直接过渡页脚；旧模板不带标记时维持原行为，不新增或改写事实。

> 本文以当前 `0.11.0` 已实现架构为主；Phase 11/12/13/14/15/16、A/B 权重实验模式与本地 Web 管理控制台均已实现。Phase 10 的观察验收仍待执行；Phase 17 的扩展架构只在后文摘要展示，规划节点、表和命令不得视为当前能力。

## 1. 架构定位

2026-10-10 编辑工作台增量继续共用既有 review/rank/compose 业务层与 Operation Queue，没有新增服务或迁移。reset 为 review 动作审计边界，历史记录不删除；层级/栏目分别使用最新有效动作。Web 调整版沿用已有输入快照并采用独立 profile_version，保留旧 Edition。通用 compose 同身份且内容一致时复用原 Edition，内容变化时要求新版本，不覆盖旧 Edition；现有快照不等于冻结当前排序、Context 和全部微信补充元信息。产品与后续输入计划契约见 [编辑工作台计划](design/editorial-workbench-product-plan.md)。

采用单仓库、单进程优先的模块化单体（modular monolith）与端口/适配器边界。这样保留 MVP 的低运维成本，同时避免将 HTTP、SQLite、Codex 或具体俱乐部写进领域核心。

```mermaid
flowchart LR
  Trigger["外部触发器<br/>手工 / Scheduled task / cron"] --> CLI["CLI / Job Orchestrator"]
  Browser["本地浏览器"] --> API["FastAPI /api/v1"]
  API --> Queue["SQLite Operation Queue<br/>单 Worker"]
  Queue --> APP["Application / Pipeline Services"]
  CLI --> APP
  APP --> Sources["Source Adapters"]
  Sources --> Normalize["Normalize + Exact Deduplicate"]
  Normalize --> Provenance["Origin / Provenance Resolver"]
  Provenance --> Story["Story Cluster + Lifecycle"]
  Story --> Facts["Fact Ledger + Verification"]
  Facts --> Score["Confidence + Importance"]
  Score --> Classify["Classification + Context + Rank"]
  Classify --> Edit["受约束中文编辑"]
  Edit --> Compose["InputSnapshot + EditionSpec"]
  Compose --> Render["Markdown / HTML / JSON / Cards"]
  Edit --> Legacy["DailyReport 兼容链路"]
  Legacy --> Render
  Sources --> DB[("SQLite")]
  Normalize --> DB
  Provenance --> DB
  Story --> DB
  Facts --> DB
  Compose --> DB
  Legacy --> DB
  Queue --> DB
  Render --> Outputs["Versioned outputs/"]
```

当前图是已实现的主链路。Phase 1～16 已实现：配置/存储/日志、采集、规范化与去重候选、来源追踪、Story、Fact、评分、中文编辑、日报与卡片、流水线编排与锁、EditionSpec 与输入快照（Phase 11）、Profile/Prompt/模板注册表与多模板渲染（Phase 12）、Story 分类 + Editorial Context + 可解释排序 + 人工 review（Phase 13）、转会 Claim 账本与概率快照（Phase 14）、信源候选发现 + Dossier 审批 + 健康度/可靠度快照（Phase 15）、比赛/国脚结构化数据与赛程驱动 Context（Phase 16）、A/B 权重实验模式（自我进化）。Phase 10 的评测工具已实现，7～14 天影子运行观察待执行。

## 2. 模块职责与依赖方向

| 模块 | 职责 | 不应负责 |
| --- | --- | --- |
| `config` | 读取、组合、验证、版本化配置 | HTTP、数据库业务逻辑 |
| `domain` | 值对象、实体、枚举、纯策略 | SQLAlchemy、Typer、具体 Provider |
| `sources` | 将外部协议转换为采集契约 | 聚类、评分、写稿 |
| `extraction` | 正文、元数据和基础出处线索 | 决定新闻是否发布 |
| `pipeline` | 用例编排与阶段契约 | 直接创建网络客户端/全局状态 |
| `storage` | 迁移、Repository、事务与查询 | 编辑规则和 Prompt |
| `ai` | 结构化语义能力端口与 Provider | 抓网页、持久化、调度 |
| `render` | 从 DailyReport 渲染确定格式 | 自行补事实或改变评分 |
| `jobs` | 锁、重跑、阶段状态、失败策略 | 具体解析选择器 |
| `web` | FastAPI 查询/操作适配、能力注册表、持久化单 Worker | 复制业务规则、任意 SQL/Shell/路径 |

依赖规则：外层适配器可以依赖领域契约，领域层不得反向依赖 Typer、SQLAlchemy、httpx、Playwright 或任何 LLM SDK。

## 3. 当前数据链路

```text
SourceConfig
  → RetrievedArtifact（原始响应元数据/内容引用）
  → NewsItem（标准化文章）
  → ProvenanceEdge（发布者/转载/原始记者关系）
  → Story（现实事件及生命周期）
  → Fact + FactEvidence（声明与支持/反驳证据）
  → StoryDecision（可信度、重要度、发布层级与解释）
  → StoryClassification + EditorialContext + RankDecision
  → Story 中文编辑字段（受 Fact 与原始材料约束）
  → InputSnapshot → EditionSpec（模块化编辑结果）
  → RenderArtifact（Markdown/HTML 与 Manifest）
  ↘ DailyReport → JSON/Markdown/HTML/PNG（兼容链路）
```

关键改动：原文中的 `StorySource` 与 `FactSource` 不只是简单关联表，而是需要承载关系类型、证据角色、解析方法和人工修订来源的可审计记录。

## 4. 静态配置与运行数据

### YAML（Git 管理）

- 当前 YAML 包含 app、clubs、sources、reporters、scoring、normalization、clustering、quality、ai、prompts（`polish.zh.v1`、`calibration.propose.v1`）、editorial（Profile/内容模块/模板）、classification、contexts、ranking、transfers、reliability、match、wechat，共 18 份必需配置，另有可选的 coverage.yaml（事件选稿策略，合入 editorial.coverage）；分类/模块/排序/转会/可靠度/比赛策略均为独立配置；
- 每份配置含 `schema_version`；
- 评审和发布通过 Git 完成。

### SQLite（运行时）

- NewsItem、Story、Fact、Report、JobRun、SourceRun、证据关系；
- 每次 Job 保存配置 commit/版本/hash，不复制一套可编辑静态配置；
- Schema 通过迁移工具演进，不靠 `create_all()` 代替正式迁移。

## 5. 确定性与语义能力边界

确定性 Python 逻辑：

- HTTP/RSS、解析、时间与 URL 规范化；
- hash/唯一键、持久化、锁、重试、评分规则；
- Schema 验证、渲染和来源链接。

LLM 语义逻辑：

- 规则无法解决的分类和同事件复核；
- 事实候选抽取、矛盾描述、受约束摘要；
- 基于已批准 Fact 的中文表达。

LLM 必须接收结构化材料并输出 JSON Schema。采集内容放入“材料”字段，不得拼成可执行指令；模型记忆不能成为事实来源。

## 6. 调度决策

业务系统只暴露可重复执行的 CLI。触发器是可替换适配器：

- 个人验证：ChatGPT/Codex Scheduled task；
- 本机稳定运行：Windows Task Scheduler 或 cron；
- CI/服务器：GitHub Actions、容器 CronJob 或云调度（后续评估）。

OpenAI 官方文档说明，桌面端 Scheduled tasks 访问本地项目时依赖机器开机、App 运行和项目路径存在，因此它适合 MVP 验证，但不能成为领域逻辑或唯一生产 SLO 基础。`codex exec` 可作为 AI Provider 的一种实现，但 Provider 契约不能绑定 CLI 事件格式。

## 7. 时间语义

- 所有数据库时间存 UTC 且带时区；
- 保存来源原始时间文本和解析结果，解析失败不得伪造时间；
- 抓取窗口默认 30 小时以覆盖失败重跑；
- 日报业务日期按 `Asia/Shanghai`；俱乐部事件解释保留 `Europe/Rome`；
- 去重键和幂等键必须包含明确的业务日期与配置版本。

## 8. 安全与合规边界

- URL 仅允许 `http/https`，解析 DNS 后阻止本机、内网、云元数据地址；
- 限制重定向次数、响应体大小、MIME、超时、并发和 User-Agent；
- 不绕过验证码、登录、付费墙、robots 或技术限制；
- 密钥从环境/密钥服务读取并日志脱敏；
- 来源合规清单记录许可、ToS、robots、引用方式、全文/图片留存和复核日期；
- 原图和俱乐部商标默认不进入对外产物，除非取得明确授权。

## 9. 运行状态与失败策略

当前状态层级为 `JobRun → StageRun → SourceRun`，保存开始/结束、状态、计数和错误信息。下列策略中，单源隔离和独立 `collect` 的 all-failed/partial 汇总已实现；required Source 降级仍是目标策略，尚未完整进入 `run`：

- 可选源失败：继续，Job 可为 `PARTIAL_SUCCESS`；
- 必需权威源失败：目标为日报仅生成草稿并标记 `DEGRADED`，默认不允许自动发布；`run` 的 all-failed（Job `FAILED` 终止）与 partial（Job `PARTIAL_SUCCESS`，成功采集稿件继续审稿并自动上传草稿）传播已实现，required Source 配置仍缺失；
- AI 失败：保留确定性中间产物，可重跑语义阶段；
- Renderer 失败：不得回滚已采集事实，但 Job 未达到发布完成状态；
- 锁过期：需检查前一运行心跳和输出完整性，不能简单覆盖。

`--dry-run` 已回滚数据库、隔离渲染产物到 `outputs/dry-run/<run-id>/` 并跳过微信请求；采集 HTTP 与编辑 LLM 仍会调用。`report` 内部与后续 `cards` 阶段还存在重复卡片渲染，需要在 Phase 10 运行语义收口中处理。

## 9.1 当前存储表

- 运行：`job_runs`、`stage_runs`、`source_runs`、`job_locks`。
- 采集：`news_items`、`retrieved_artifacts`、`dedup_candidates`。
- 事实与兼容报告：`provenance_edges`、`stories`、`story_members`、`facts`、`fact_evidence`、`story_decisions`、`daily_reports`。
- Edition 与 Artifact：`stage_artifacts`、`stage_artifact_inputs`、`input_snapshots`、`edition_runs`、`edition_modules`、`edition_items`、`render_artifacts`。
- 分类与编辑决策：`story_classifications`、`editorial_contexts`、`rank_decisions`、`review_actions`。
- 转会：`transfer_cases`、`transfer_claims`、`transfer_claim_evidence`、`transfer_claim_outcomes`、`transfer_probability_snapshots`。
- 信源治理：`source_candidates`、`source_candidate_evidence`、`source_health_snapshots`、`reliability_snapshots`。
- 比赛与国家队：`fixtures`、`lineups`、`player_appearances`、`squad_memberships`、`national_team_callups`。
- 质量与实验：`quality_evaluations`、`experiment_runs`。
- 管理控制台：`operation_requests`、`operation_events`、`audit_events`。
- 发布记录：`publication_records`（按 (edition_id, channel_id) 幂等，记录公众号草稿推送状态/external_id/重试与错误）。

Schema 只通过 Alembic 迁移演进（0001～0020），不使用 `create_all()` 代替正式迁移。

## 9.2 本地管理控制台

`club-news web` 通过 FastAPI 同源托管 `/api/v1` 和构建后的 Vite SPA。写操作不在 HTTP 请求中直接执行，而是写入 SQLite 操作队列，由单 Worker 调用现有业务函数；SSE 只读取持久化事件。控制台默认只允许回环监听，配置保持只读，Artifact 通过数据库 ID 与 `outputs` 根目录校验访问。该适配层不改变 YAML、CLI 或领域契约，详细决策见 ADR-0017。

## 9.3 微信公众号草稿箱

`config/wechat.yaml` 只引用密钥环境变量（`WECHAT_APP_ID`/`WECHAT_APP_SECRET`），模板位于 `wechat/`。`wechat push` 对指定 Edition 审核并按冻结原文修订，再确定性渲染和上传封面/正文图片；正文图集或装饰素材上传失败不创建残缺草稿。上传前保存校验和命名的投递清单，按 `(edition_id, channel_id)` 原子抢占并提交 `push_uncertain`。取得远端 ID 后先记 `verifying`，回读标题、摘要、正文和图片身份/顺序一致才记 `pushed`；不一致或已知 ID 失效记 `verify_failed`，保留回执并告警。无 ID 的不确定投递完整分页对账，两次间隔查询均缺失才重传。同内容同账号复用回执；内容或账号变化拒绝覆盖。部分信源失败保留 `PARTIAL_SUCCESS`，成功采集稿件继续处理；全失败在 collect 后终止。修订检查点和有限补推任务均持久化，Web Worker常驻执行，见 ADR-0026/0027。
`wechat publish` 与 Web `wechat.publish` 已实现人工发布，默认 `publish_mode: draft` 拒绝执行；`manual` 才放行。状态 `0` 解析及异步发布恢复已修复，真实正式发布仍未验收；详见 [项目进展](project-status.md)。

## 10. 演进边界

SQLite、单进程和一个俱乐部是部署选择，不是领域约束。当满足以下任一条件才评估拆分：写并发明显、单次运行超过窗口、多个俱乐部隔离需求、对象存储需求、审计/权限要求或 SQLite 锁成为实测瓶颈。

当前 DailyReport 仍是兼容模型：栏目固定为 `headline/news/brief`，同一俱乐部同一日期只保存一份。多 Profile 与多模板已由 EditionSpec/EditionRun 实现；多渠道生产仍未实现。


## 11. 每日业务流程图（端到端）

```mermaid
flowchart LR
  T["定时触发<br/>每日早晨"] --> R["run 全流水线"]
  R --> C["采集<br/>Inter Official + FCInterNews + Football Italia"]
  C --> N["规范化 + 精确去重候选"]
  N --> P["来源追踪<br/>Publisher/Origin/Reporter"]
  P --> S["Story 聚类 + 生命周期"]
  S --> F["Fact Ledger + 冲突组"]
  F --> SC["评分<br/>Confidence/Importance"]
  SC --> E["edit 中文润色"]
  E --> D["DailyReport JSON"]
  D --> RD["Markdown / HTML / 卡片"]
  RD --> H["人工审核"]
  H -->|"MVP 1.0"| W["公众号草稿（已实现）→ 人工发布（已有代码，待验收）"]
  W -.->|"后期"| V["视频版日报（规划中）"]
```

`run`/`report` 只把采集时间落在 `--since-hours` 窗口内（默认 `app.job.lookback_hours`）的 Story 纳入日报，各栏目（头条/新闻/简讯）内部按新闻原始发布时间倒序；内容工作台 Story 列表同样按原文时间倒序，并支持 `scope=all|publishable|translated|hold` 过滤（默认只显示可发布）。

## 12. 数据流程图

```mermaid
flowchart LR
  SRC["信源 (RSS/HTML)"] --> ART["retrieved_artifacts<br/>响应证据 hash + 预览"]
  SRC --> NI["news_items<br/>幂等 (source_id, external_id)"]
  NI --> DC["dedup_candidates<br/>只标记不合并"]
  NI --> PE["provenance_edges<br/>publisher/origin/reporter"]
  NI --> SM["story_members"]
  SM --> ST["stories"]
  ST --> FA["facts + fact_evidence"]
  ST --> SD["story_decisions"]
  SD --> ED["stories 中文编辑字段<br/>title_zh/body_zh/edit_status"]
  ED --> DR["daily_reports"]
  DR --> OUT["outputs/<date>/<club>/<br/>JSON/MD/HTML/cards"]
  RUN["job_runs/stage_runs/source_runs<br/>job_locks/quality_evaluations"] -. 审计与进度 .-> OUT
```

## 13. 模块化内容架构与 Phase 17 扩展边界

```mermaid
flowchart LR
  CF["Story / Fact / BaseDecision"] --> CTX["EditorialContext"]
  CTX --> MOD["Module Assignment"]
  MOD --> RK["Contextual Ranking"]
  RK --> CP["Compose EditionSpec"]
  CP --> RS["RenderArtifact"]
  RS --> TXT["Markdown / HTML / WeChat"]
  RS --> AUD["Audio Production"]
  RS --> VID["Video Production"]
  TXT --> REV["Review / Publish"]
  AUD --> REV
  VID --> REV
  ART["Versioned Stage Artifacts"] -. 输入快照与回放 .-> CTX
  ART -. 输入快照与回放 .-> CP
```

图中到 Markdown/HTML 的 Edition 主链与 Phase 11～16 领域能力已实现；微信公众号草稿箱与人工发布代码已实现（迁移 0020、ADR-0020）；全自动正式发布、音频、视频仍属 Phase 17 规划。整体遵守以下边界：

- InputSnapshot + Stage Artifact 已固定 `compose` 输入并形成 Edition/Render DAG；collect～edit 的全节点不可变输入覆盖仍待扩展。
- EditionSpec 决定模块、顺序、内容和来源；Renderer 不再访问 Story/Fact 补写内容。
- EditionProfile 组合模块策略、排序策略、Prompt、布局模板和渠道规则。
- Confidence、Content Priority 与 Transfer Probability 分离。
- Source Discovery 只产生候选，人工批准 Dossier 后才能启用。
- 当前 `DailyReport` 作为 v1 兼容模型保留；`report` 命令为兼容入口，同时产出默认 Edition 与模板渲染。
- 已实现：`input_snapshots`（迁移 0013）、`compose --as-of/--input-run`、Artifact DAG、`editorial.yaml` Profile/模板注册表与 `prompts.yaml` Prompt 注册表（ADR-0012、0016 Accepted）、Phase 13 四表（迁移 0014，ADR-0013 Accepted）、Phase 14 五表（迁移 0015，ADR-0014 Accepted）、`source_candidates/source_candidate_evidence/source_health_snapshots/reliability_snapshots`（迁移 0016，ADR-0015 Accepted）、`fixtures/lineups/player_appearances/squad_memberships/national_team_callups`（迁移 0017）、`experiment_runs`（迁移 0018）。
- 建议表结构、业务状态机、失败语义和验收场景见 `docs/design/modular-editorial-platform.md`。

### 公众号分享卡片元数据

2026-10-04 分享卡片改为从 Edition 已选标题确定性提取：保留 issue_title 品牌，外部标题优先前两条新闻，简介覆盖前三条；默认省略外部日期/刊号，正文品牌头部的日期/刊号保留。certainty_label 保留在后台与 Edition，2026-10-28 起不再自动拼入外部标题/简介，长文本优先按完整首句/要点缩短，必要时省略号截断。配置在 wechat.card（include_date、title_max_chars/title_max_items、digest_max_chars/digest_max_items、item_max_chars、confirmed_labels），defaults.digest 仅为空内容回退。标题/简介参与既有内容指纹、结果与发布审计；已推 Edition 不原地覆盖，使用新 Edition 供对照。

`build_draft_article → build_card_metadata` 共用在 CLI/Web/run；不额外调用 LLM，不改变 Edition/Fact/排序。分享摘要是有限条重点标题/完整要点的集合，非正文全文摘要。空标题跳过，同 Story 去重；过长品牌等无法容纳新闻内容的长度配置明确报错。

## 2026-10-30 内容一致性契约

2026-11-01 起，同源同 ID 的材料变化会追加不可变 NewsItem 修订，原站身份、前版 ID 与修订序号记录在既有 JSON 字段中，采集集合绑定实际修订 ID，聚类排除旧版；纯刷新日期不产生新内容。显式集合仍检查已存正文的发布时间，防止旧材料被当作本期新闻。详情日期和媒体自我推广准入规则见 [ADR-0023](adr/0023-source-content-revisions.md)，无新迁移。

本次实际采集输入、媒体限定评分、保守聚类、Profile全栏目校验、逐条选择审计及续跑/草稿版本绑定见[ADR-0021](adr/0021-content-selection-consistency.md)。Schema未迁移；旧Edition和已上传草稿保留。

### 2026-10-31 主体资格与正文图集契约

可信来源与主题资格分离: 开启 `editorial.primary_subject_only` 后, edit在既有中文编辑调用内返回结构化 `club_relevance`, 按原文主旨判断, Python校验关系/布尔值/材料索引并映射实际URL。失败先清除旧准入, 标记编辑错误; report、snapshot、compose与Web可发布查询均拒绝缺失或否决的判断。run额外依据实际抓取集合记录范围未审核数量, 未完成则停止自动建稿。

官网正文组件的配图、标题锚点与日期保存到既有 `NewsItem.data.body_media`, 冻结经过InputSnapshot到Edition模块render_hints。Wechat按明确段落锚点插入全部照片, 不再用封面代替图集; 任何必需正文图上传失败都停止建稿。封面/来源时间等旧补充元信息仍可能查询数据库, 此次未把这些旧字段全部冻结。无新Schema; 修订采用新快照和新Edition, 不改历史产物。设计与边界见[ADR-0022](adr/0022-club-scope-and-body-media.md)。
