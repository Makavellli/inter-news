# 新闻系统运行机制与调整指南

- 核查日期：2026-10-30；版本：0.11.0；数据库迁移：0020。
- 依据：当前工作区代码、CodeGraph 索引、配置和 2026-10-03 真实账号联调记录。
- 本文描述当前实现；建议任务和后续规划分别标注，不把设计目标当成现有能力。
- 快速导航：[代码图谱](../codegraph/README.md)、[当前任务和验收](../project-status.md)、[运行手册](../operations/runbook.md)、[参数说明](../system-parameters.md)、[路线图](../../ROADMAP.md)。

## 1. 系统整体如何运行

这是一个 Python 模块化单体：同一套业务函数既能从 CLI 执行，也能由本地 Web 控制台提交操作。它先把外部报道存成原始新闻，再识别事件、证据和可信度，选择中文稿件，编成固定内容版本 Edition，最后渲染和上传公众号草稿。

```mermaid
flowchart TB
  CLI[CLI / 外部调度器] --> Runner[run_pipeline：14 节点编排]
  UI[React / Vite 本地控制台] --> API[FastAPI：权限与操作受理]
  API --> Queue[SQLite operation_requests]
  Queue --> Worker[单 Worker 串行执行]
  Worker --> Runner
  Worker --> Single[单阶段 / 管理操作]
  YAML[YAML 配置 / Prompt / 模板] --> Runner
  Runner --> Sources[信源适配器 / 安全 HTTP]
  Sources --> Sites[Inter Official / FCInterNews]
  Runner --> Core[规范化 / 来源 / 事件 / 事实 / 编辑决策]
  Core --> DB[(SQLite：业务、证据、运行、审计)]
  Core --> LLM[中文润色 Provider：当前 DeepSeek]
  Core --> Edition[快照 → EditionSpec → 渲染]
  Edition --> Files[outputs：JSON / Markdown / HTML / 卡片]
  Edition --> Wechat[素材上传 → 微信草稿箱]
  Wechat --> Human[手机预览与人工复核]
  Human -.人工命令与 manual 闸门.-> Publish[freepublish 正式图文发布]
```

当前没有 Kafka、Redis、独立爬虫集群或分布式 Worker。SQLite 同时承担业务库和控制台操作队列。`daily_run_at: 08:00` 是配置值，代码没有内置每日定时触发器；自动按时运行需要外部调度器调用 CLI。控制台 Worker 的轮询是处理已提交操作，不会自行每天创建新闻任务。

控制台只允许回环访问，提供本地 RBAC、操作幂等键、事件/SSE 和审计；它不是已上线的公网多用户后台。当前登记 49 个操作能力、14 个阶段契约；CLI 有 52 个业务叶子命令，另有 `web` 启动入口。这些数量不代表 49 条独立流水线。

代码入口：`cli.py::run_cmd`、`jobs/runner.py::run_pipeline/_dispatch`、`web/app.py::create_app`、`web/services.py::ConsoleService.execute_operation`、`web/worker.py::OperationWorker`。

## 2. 一次 run 的 14 个节点

```mermaid
flowchart LR
  A[collect] --> B[normalize] --> C[dedupe] --> D[provenance]
  D --> E[stories] --> F[facts] --> G[score]
  G --> H[classify] --> I[context] --> J[rank]
  J --> K[edit] --> L[report / compose / render] --> M[cards] --> N[wechat 草稿]
```

| 节点 | 实际工作与输出 | 主要调整入口 | 代码入口（src/club_news 下） |
| --- | --- | --- | --- |
| collect | 按启用信源依次采集，写 NewsItem、抓取 Artifact、SourceRun；单源失败隔离 | sources.yaml、适配器、HTTP 超时/重试/限速 | jobs/runner.py::_collect_inline；sources/* |
| normalize | 规范 URL、正文、时间及 body_hash | normalization.yaml | pipeline/normalizer.py::normalize_club |
| dedupe | 按 URL/正文 hash 写精确重复候选；不删除或合并新闻 | 规范化规则、候选判断 | pipeline/deduper.py::dedupe_club |
| provenance | 标出 publisher 与 origin/reporter；未知出处保持 unknown | reporters.yaml 的别名 | pipeline/provenance.py::analyze_provenance |
| stories | 把同一现实事件的报道聚为 Story，更新生命周期 | clustering.yaml | pipeline/clusterer.py::cluster_stories |
| facts | 建 Fact/Evidence 和冲突组；主流水线目前使用规则 + MockProvider | 事实规则、Provider 接口 | pipeline/facts.py::build_facts；runner.py 的 facts 分支 |
| score | 可信度、重要性、main/news/brief/hold 与来源限定 | scoring.yaml、Source authority 角色 | pipeline/scorer.py::score_stories |
| classify | 按规则分类主题、球队范围；目前不是 LLM 分类 | classification.yaml | pipeline/classify.py::classify_stories |
| context | 计算比赛期、转会期、国家队窗口等情境；结合赛程/征召和人工覆盖 | contexts.yaml、match.yaml、结构化比赛数据 | pipeline/context.py::build_editorial_contexts |
| rank | 在可发布候选中计算 P0～P3、ContentPriority、栏目和顺序，应用人工纠偏 | ranking.yaml、editorial.yaml、review | pipeline/rank.py::rank_stories |
| edit | 对 main/news/brief Story 翻译和润色；单篇失败记录错误，全部失败抛错 | ai.yaml、prompts.yaml::polish.zh.v1 | pipeline/editor.py::edit_stories |
| report | 生成旧 DailyReport；同时冻结输入、compose 默认 Edition、渲染 Markdown/HTML，并生成卡片 | 时间窗、Profile、普通渲染模板 | pipeline/report.py；compose.py；runner.py::_compose_default_edition |
| cards | 再生成旧日报的头条 HTML 卡片；当前与 report 有重复工作 | render/cards.py 的样式 | render/cards.py::render_cards |
| wechat | 条件满足时把 Edition 上传到草稿箱；不是正式发布 | wechat.yaml、微信兼容模板 | wechat/publisher.py::push_edition_draft |

`run` 的 report 节点包含 compose/render，所以命令输出里没有另外两个同名阶段。独立 `compose`、`render` 命令仍可用于调整与重放。卡片目前默认生成 HTML，不能因为有 cards 节点就认为已经产出 PNG、音频或视频。

### 哪些是 AI，哪些是规则

当前 DeepSeek 负责中文翻译/润色。来源识别、聚类、基础评分、分类、情境、排序和稿件编排主要由确定性 Python/配置完成；主流水线的事实阶段显式传入 MockProvider，不能描述为已经完成真实模型的全面事实抽取或独立事实核验。Fact 带证据引用，也不代表系统证明该报道一定真实。

`edit` 按基础 StoryDecision 的可发布层级选取待处理 Story，不是只处理最终 Edition 的几篇。完整run已传入本次确切news_item_ids，只编辑本次合格候选；独立edit未指定范围时仍处理全库可发布稿，也没有自动跳过已翻译稿的判断。

## 3. 一条报道如何变成公众号稿件

| 对象 | 解决的问题 | 不能混淆的边界 |
| --- | --- | --- |
| NewsItem / RetrievedArtifact | 原文 URL、标题、正文、发布时间、采集时间、图片及抓取证据 | 采集数量不等于新插入数量或可发布数量 |
| DedupCandidate | 两条原始记录是否为精确重复 | 这里只标记候选，不实际合并 |
| ProvenanceEdge | 谁发布、最初是谁报道、引用了哪位记者 | 多个转载网站不是多个独立 origin |
| Story / StoryMember | 多篇报道是否属于同一事件 | 一个 Story 可对应多个 URL，不是最终文章 |
| Fact / FactEvidence | 结构化说法及其证据、冲突 | 有引用不等于事实已被外部验证 |
| StoryDecision | 是否达到可发布层级、可信度和基础重要性 | 属于入选门槛，区别于版面优先级 |
| Classification / Context / RankDecision | 主题、当天关注背景、栏目、排序及分项解释 | 提高排序权重不会自动让 hold 新闻获得可发布资格 |
| InputSnapshot | 冻结候选的文字、决策、事实 ID 和来源 URL | 未指定已有快照时，从当前库生成 |
| EditionSpec | 一期稿件的模块、顺序、中文标题/正文和证据引用 | 选择内容，与视觉模板分离 |
| RenderArtifact / manifest | 某 Edition 的普通模板输出和版本清单 | 普通 render 和公众号 render 是两条渲染路径 |
| PublicationRecord | 某 Edition/渠道的上传或发布状态、外部 ID、指纹、错误 | 草稿 pushed 不是正式 published |

可以把内容选择分成三道判断：**score 决定资格，rank 决定关注顺序，compose/Profile 决定本期容纳哪些稿件**。修改栏目容量、权重或翻译风格，应分别落在对应层，避免用样式或 Prompt 掩盖上游选稿问题。

普通渲染只消费 EditionSpec，不新增事实。公众号渲染目前额外通过 `_enrich_story` 回查 Story 成员，补图片、原文发布时间和分类元信息；这些字段没有全部冻结在 Edition 内。因此“同一个 Edition 的公众号输出完全脱离数据库可重放”还不是当前保证。Story 重建后尤其应检查这条关联。

### 当前数据刷新方式的影响

- NewsItem 的 `(source_id, external_id)` 冲突处理是 `do_nothing`。同 URL/外部 ID 再次抓取通常不会更新原正文或 collected_at；“upsert”方法名不代表正文修订已支持。
- `stories` 阶段删除该俱乐部旧 Story/成员并重建，ID 会变化；facts、provenance、score 等也存在重算/替换行为。不能把每次 run 当作仅增量追加，或假定长期人工 Review/Claim/图片关联永远保持原 Story ID。
- 部分规则仍有代码默认值、启发式系数与词表，尚未全部 YAML 化。例如 rank 的新颖度/球迷兴趣初值、固定 diversity_adjustment；这些分项是当前近似策略，不是已训练好的模型。
- Context 的分类密度统计当前覆盖该俱乐部分类记录，没有同一个 `since` 时间窗；历史库可能影响“当天情境”。

以上是代码核查发现的调整风险，尚未在本次实现改造。需要针对性样本/回归验证，不能凭配置名称假定它们已经解决。

## 4. 时间窗、重放与续跑

`run --since-hours 30` 的采集下限是执行时刻减 30 小时。完整run的日报/输入快照以实际抓取集合为准；重复抓取命中的已有文章也纳入，但不重写首次采集时间。独立report/compose指定since时，同时限制采集与原文发布时间，只携带范围内成员及Fact证据。最终栏目可以按原文发布时间排序；筛选与排序使用不同时间。

`--date` 指定业务日期，不会把采集窗口自动移到那个历史日期。`compose --as-of` 约束可见决策上限，但从当前可见的库状态构造快照，不是把整个 SQLite 恢复到过去。精确复用已冻结候选优先用 `--input-snapshot`；`--input-run` 要求已有绑定到那次运行的快照，主run已保存input_snapshot_id和确切edition_id，固定运行重放优先读取该绑定。

还需区分：冻结候选内容与冻结整个编辑环境。compose 的模块编排仍读取日期对应 RankDecision、Context、Profile 等状态；仅固定候选快照，不足以保证修改编辑政策后得到完全相同的 Edition。已经存在的 Edition 可以直接 render，不需重新 compose。

`run --resume-from rank`仍新建Job，继承同俱乐部/日期最近一次运行的确切采集集合、原since与健康度。配置hash变化或旧记录无绑定时拒绝。wechat只使用Job绑定Edition，不能按日期挑其他Profile；原采集失败在续跑时仍阻止自动上传。required Source仍是T3剩余工作。

`run --dry-run` 回滚数据库，文件隔离至 `outputs/dry-run/<run-id>/`，跳过所有微信请求；仍可能访问新闻网站和调用模型。纯本地样式检查使用 `wechat preview <edition-id>`，它不上传素材。

## 5. 公众号模板与发布机制

### 视觉基准

认可的视觉基准是 [v2 Demo](../../wechat/meazza_post_wechat_template_refine_v2_demo.html)，保留原文件。生产入口是 `config/wechat.yaml::template_path`，目前指向 [v4 微信兼容模板](../../wechat/meazza_post_wechat_template_refine_v4.html)。完整差异和验证边界见 [样式全量对比](../wechat-style-comparison.md)。

| 部位 | Demo 基准与当前对齐方式 |
| --- | --- |
| 品牌头部 | 深蓝 #071D49、金色 #D1B57A、29px 标题、677px 最大宽度；6px 米色外层 + 16px 内边距维持 22px 阅读起点 |
| 序号 | 内容 34px + 1px 金边，数字 12px/800；与标签为相邻行内元素，右间距 10px、垂直居中 |
| 标签 | 紧邻序号 10px；11px 字、4px×8px 内边距、米色底、1px 边框、4px 圆角、line-height:1 |
| 摘要 | 直接铺在 #F8F5EE 底色；正文 15px；要点 12px/1.7；无额外内层卡片 |
| TODAY'S MAIL | 中间固定 128px，左右细线；不用百分比扩大中间留白 |
| 新闻间隔 | 来源框后 24px；左蓝线 + 固定 46px 双金星 + 右黑线；无表格外框 |
| 标题/正文 | 标题按层级 20/22px，正文 15.4/16px、1.9 行高，段后 16px；图片圆角 8px |
| 尾部 | Forza 蓝、Inter 黑、双金星、118px 蓝黑双色细线 |

用户手机截图证实表格列宽没有按参数显示，后续 API 又移除 calc 宽度。当前没有表格/calc：序号/标签为相邻 inline-block、间距 10px；TODAY'S MAIL/双星为整行背景 PNG 细线 + 128px 米色/46px 白色中心遮罩。不使用 flex、定位或负边距。`article divider` 成对注释标记只在前 N-1 条显示，旧模板不带标记时行为不变。米色背景落实在正文 section，新闻区显式白底，主题/标题/来源左对齐，来源 span 保留蓝色。assets 支持 img src/style url()、仅模板目录内 PNG/JPEG，hash 进入指纹；单条引用 5 种装饰，多条 6 种。斜纹补 min/max-height。API 和安全版仍调用 `sanitize_wechat_html`；`draft_title_prefix` 只放外部标题。

当前截图复核版通过 184 项测试和同内容校验；IP 加白后已上传/回读/复推通过，背景 URL、尺寸/居中/no-repeat、128px/46px 遮罩、序号/主题间距保留。背景 URL 的 HTML &quot; 转义需要读取解析后的 style；img src 可能变成 data-src。API 保留不能证明手机最终绘制，背景线/遮罩、斜纹高度、阴影、字体、渐隐颜色分布和外部超链接仍需手机复核。

字号现位于 `wechat.yaml::typography`，由 publisher 传给正文 renderer；正文行高/段落间距等仍在 `wechat/renderer.py::render_body_html`。普通 `editorial.yaml` 模板主题不控制这份公众号 HTML。装饰素材 hash 进入指纹，装饰上传失败停止建稿；同内容复推复用原 ID，不再次上传。

### 上传和状态

```mermaid
flowchart LR
  E[Edition] --> H[模板填充 + 安全样式]
  H --> F[计算内容/选项/账号指纹]
  F --> R{已有相同草稿?}
  R -->|是| Reuse[复用 media_id]
  R -->|无| Upload[封面素材 + 正文图片上传]
  Upload --> Intent[提交本地 push_uncertain 意图]
  Intent --> Add[微信 draft/add]
  Add --> Saved[本地 pushed + media_id]
  Add -.结果未知.-> Check[保留意图，人工对账]
  Saved --> Review[手机预览 / 人工复核]
  Review -.manual 闸门 + publish 命令.-> Submit[freepublish/submit]
  Submit --> Poll[publish_id 轮询 / 恢复]
  Poll --> Terminal[published 或 publish_failed]
```

草稿推送目前真正通过了认证企业公众号的素材上传、新增、回读与相同内容复推验证。原异常草稿及对照版本保留，手机样式验收仍未完成。正式发布状态/恢复已离线验证，没有实际正式发布验收。`freepublish` 是正式图文发布接口，不等同于向订阅者群发消息；群发消息未实现。

2026-10-04 用户确认配置为 `auto_push: true`、`publish_mode: draft`，run 自动创建草稿，正式发布仍须人工操作。微信跳过节点明确记 SKIPPED 与原因；旧 SUCCESS 缺少上传回执时显示待核对。正文图片上传失败的现有路径会保留原 URL，需要复核，不能据节点成功认定所有图片均已转微信图床。

## 6. 失败、事务与观察点

| 情况 | 当前行为 | 检查位置 |
| --- | --- | --- |
| 全部信源失败或没有启用源 | collect 后停止，Job FAILED | source_runs、execution-report.json |
| 部分信源失败 | 继续内容处理，Job PARTIAL_SUCCESS；本次自动推草稿跳过 | SourceRun 错误、微信阶段降级原因 |
| 权威源失败 | 尚无 required/optional 单独建模；仍用部分失败规则 | T3 待实现，不可假定已有 DEGRADED |
| 某篇中文编辑失败 | Story 记 error，其余继续；compose 可回退原文 | stories.edit_status、编辑警告、Edition 正文 |
| 微信响应未知 | 保留 push_uncertain / publish_unknown，阻止盲重试 | publication_records 与远端草稿核对 |
| 已有 publish_id 轮询超时 | 留 publishing，后续 publish 沿原 ID 查询 | publication_records.payload.publish_id |
| 控制台重启 | running 操作重新排 queued，由单 Worker 执行 | operation_requests/events/audit_events |
| 重复完整 run | 俱乐部 Job 锁阻止重入；需查看锁归属 | job_locks、locks CLI |

正常业务写入主要在同一 Session 中完成，但微信新增/发布前会提前提交意图与相关业务数据。因此不存在跨 SQLite 与微信 API 的整体原子事务；后续节点失败也不能保证此前远端副作用撤销。需要依靠持久状态和对账恢复。

Job SUCCESS 是技术执行结果，不代表新闻完整性、中文编辑质量、素材许可、手机排版或正式发布都通过。`evaluate/quality` 尚不是每次 run 自动阻断发布的质量闸门。控制台幂等键也不替代微信业务层的防重复和不确定状态处理。

排查一篇稿件：Publication → Edition item → 快照/RankDecision/StoryDecision → StoryMember → NewsItem URL；如有结构化事实，再沿 FactEvidence 回到原文。检查当前库引用时注意 Story 的重建行为，已冻结 Edition 内的标题/正文/URL 应一起保存。

## 7. 想调整哪一环，应改哪里

2026-10-10 已增加 Web 当日排序贡献、强规则和人工历史，支持提升/降权/隐藏/换栏目/reset、显式重算与固定快照的独立调整版。操作见 [Web 说明](../web-console.md)；采集分组、社交账号、球迷风格 Prompt 和策略配置编辑的后续契约见 [产品计划](../design/editorial-workbench-product-plan.md)。列表与 RankDecision、最终 Edition 的阅读位置是不同概念；精确拖拽排序尚未实现。

| 想解决的问题 | 先检查/调整 | 应重跑或复核 | 相关回归证据 |
| --- | --- | --- | --- |
| 漏抓、抓取过慢、原文缺正文 | SourceRun → Adapter 列表/详情解析 → sources.yaml/HTTP | 单源 source test；再 collect | test_adapters、test_collector、test_http |
| 同一新闻出现两次 | 先分清精确重复还是同事件；normalize/dedup/cluster 与 Edition 头条去重 | normalize → dedupe → stories 及后续节点 | test_normalize_dedup、test_stories、test_phase13 |
| 转载被误判多方证实 | reporters 别名与 ProvenanceEdge 的 origin | provenance → facts/score → rank/compose | test_provenance、test_scorer |
| 低可信传闻入选、重要新闻漏选 | scoring 门槛、authority 角色、限定语 | score 及下游；人工标注 evaluate | test_scorer、test_evaluate |
| 分类/标签不对 | classification 关键词、标题与正文信号范围 | classify → context → rank → compose | test_phase13；检查栏目 title 与源 category 的区别 |
| 比赛结果没做头条 | Fixture、Context、强规则、compose 比赛叙事守卫 | context → rank → compose | test_phase13、test_phase16 |
| 栏目太多、篇数不合适 | editorial Profile 的 module_capacity/module_policy；rank 模块分配 | rank → compose → render | test_phase12、test_phase13 |
| 新闻顺序不合口味 | ranking 分项 breakdown 与人工 review；先做 A/B | rank → compose；experiment 对比 | test_experiment、test_phase13 |
| 中文译名、措辞、时区错误 | ai Provider、polish.zh.v1、原文事实/时间 | edit → 生成新快照/Edition → render | test_editor、test_ai；人工核事实 |
| 序号/标签/分隔线或字体不对 | v2 Demo → v4 模板/assets → typography/renderer → sanitizer | wechat preview；新对照 Edition 草稿；手机预览 | test_wechat/test_wechat_assets + 回读 HTML；API 保留 CSS 不是视觉验收 |
| 不同 Profile 草稿串稿或续跑漏降级 | run 的 Edition 选择与 SourceRun 绑定 | T3 修复后覆盖多 Profile/失败续跑 | test_runner_cards、test_wechat |
| 草稿重复或上传响应丢失 | 内容/账号指纹、Publication 状态与远端草稿 | 人工对账；不直接删本地状态重试 | test_wechat |
| 每日没有自动启动 | 检查外部调度是否实际存在、工作目录/环境 | 固定环境调用 run，观察 Job | runbook；daily_run_at 本身不执行 |
| 转会概率/可靠度异常 | Claim origin、Outcome、Beta 参数和样本量 | transfer / outcome / reliability 显式运行 | test_phase14、test_phase15 |

只改文字/视觉时，可复用已有 Edition；改变候选资格、分类、排序或 Profile 时，需要重新 compose 形成新内容版本。已推送 Edition 的内容/模板/账号变化会触发指纹保护，不会静默覆盖旧草稿；本次按用户要求保留旧稿，用新的对照 Edition 验证。

改代码前用 CodeGraph 查询目标函数及调用者，重点覆盖 CLI、Web、run 三个入口共享路径。新增信源还需完成 Dossier 和启用审批，不能只补 sources.yaml 就认为所有网页都有通用正文解析器。

## 8. 主链以外的业务闭环

- `review`：人工隐藏、调整层级/模块及 reset，记录动作，影响下一次 rank/compose；精确位置/拖拽尚未实现。
- `match`：目前提供结构化赛程、阵容、征召、归属录入；这些数据驱动 Context。不是已经自动同步所有比赛 Provider。
- `transfer/transfer-outcome`：形成 Case/Claim/Evidence，补结果后计算概率；主 run 的 14 节点不会自动执行这些命令。
- `discovery/health/reliability`：从外链发现候选、生成信源健康快照、以 Claim Outcome 更新可靠度。候选不会自动启用；可靠度样本不足不能当成熟评分依据。
- `calibrate collect/propose`：收集纠偏信号，LLM 提案经过确定性校验；不自动改 YAML。
- `experiment run/decide/report`：A/B 配置实验与人工裁决；write-back 是明确执行的动作，不是日常 run 自我进化。
- `evaluate/quality`：Gold Set 对比与质量观察，给 Phase 10 验收提供证据。

## 9. 当前进展和后续执行顺序

已实现的是单俱乐部生产链、Phase 11～16 的内容/情境/转会/信源/比赛基线、A/B 与本地控制台，以及 Phase 17 的公众号草稿/人工图文发布切片。已有代码不等于所有 Provider、样本和真实发布均完成生产验收。

| 顺序 | 建议执行任务 | 验收标准 |
| --- | --- | --- |
| 现在 | 对照 v2 Demo 完成手机样式复核 | 圆框序号、同排标签、细线/金星、图片/来源/间距正常；保留异常稿对照 |
| 下一项开发 T3 | required Source、续跑输入/健康状态和确切 Edition 绑定 | 权威源失败不会被新 Job 掩盖；多 Profile 不串稿；恢复读取原采集健康度；覆盖失败/续跑组合 |
| 接着 T4 | 草稿删除闭环及人工对账操作说明 | 获准清理时仅处理测试稿，远端消失、本地 deleted 可核查；未知结果不重复创建 |
| T5 | 明确外部触发，连续 7～14 天影子运行 | 每天采集/内容/排序/人工耗时留证据；Recall≥90%、严重事实错误=0、无来源事实=0、重复 Story<5%、Job 成功率≥95% |
| 验收中发现再立项 | 稳定 Story 身份、增量编辑、冻结公众号元信息、同窗 Context、源正文修订 | 以具体回归样本批准范围，不在本次自动实现 |
| Phase 17 后续（规划） | 真实人工正式发布验收、审核门禁、更正/撤回、更多渠道、音视频 | 单独确认权限、素材许可、预算和责任人；全自动正式发布仍需决策 |
| V2+（规划） | 多俱乐部/账号、多用户、PostgreSQL/对象存储/分布式 Worker | 有规模证据后再引入，当前不属于既有部署 |

2026-10-04 用户已确认启用自动上传草稿，正式发布仍由 draft 闸门关闭；尚无内置定时任务。当前风险和验收证据持续记录在 [project-status](../project-status.md)。

## 10. 实际操作与 CodeGraph 调整路线

```powershell
# 在项目根目录执行，密钥保持在本地 .env
uv run club-news config validate
uv run club-news db status
uv run club-news source list
uv run club-news source test inter_official_news --since-hours 30
uv run club-news run --club inter --since-hours 30
uv run club-news quality --club inter
uv run club-news wechat preview <edition-id>

# 只改模板后先预览；改变选稿后先生成新 Edition
uv run club-news compose --help
uv run club-news render --help

# 已生成索引；查看、同步与定位
codegraph status
codegraph sync
codegraph explore "rank_stories _content_priority _build_modules_from_rank"
codegraph explore "push_edition_draft build_draft_article sanitize_wechat_html"
codegraph explore "run_pipeline _collect_inline _compose_default_edition"
```

不要把 `<edition-id>` 等占位符原样执行。CLI 参数以当前 `--help` 为准。修改评分/排序使用小样本回归与人工对照；模型调用和远端草稿验证单独进行，普通 pytest 默认离线。

主目录地图：`config/` 静态政策，`src/club_news/` 业务代码，`migrations/` 数据演进，`web/` 管理界面，`wechat/` 品牌模板，`data/` 动态库，`outputs/` 可检查产物，`docs/` 契约与验收，`tests/` 离线回归。密钥、数据库、CodeGraph 索引和生成产物不入 Git。

### 分享标题与简介的调整入口

2026-10-04 分享卡片改为从 Edition 已选标题确定性提取：保留 issue_title 品牌，外部标题优先前两条新闻，简介覆盖前三条；默认省略外部日期/刊号，正文品牌头部的日期/刊号保留。certainty_label 保留在后台与 Edition，2026-10-28 起不再自动拼入外部标题/简介，长文本优先按完整首句/要点缩短，必要时省略号截断。配置在 wechat.card（include_date、title_max_chars/title_max_items、digest_max_chars/digest_max_items、item_max_chars、confirmed_labels），defaults.digest 仅为空内容回退。标题/简介参与既有内容指纹、结果与发布审计；已推 Edition 不原地覆盖，使用新 Edition 供对照。

入口为 `src/club_news/wechat/card.py` 的 build_card_metadata，由 build_draft_article 调用。没有随机生成或额外 LLM 成本，且不会把未经确认的说法改为确定事实。若要升级为中文概括/润色，应按既有受约束 Prompt 机制另行设计，不能借卡片生成引入新事实。
