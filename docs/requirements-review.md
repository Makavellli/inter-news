# 需求与 MVP 技术设计审核

> 本文记录 MVP 基线及其修订理由。当前版本为 `0.11.0`：Phase 11～16（迁移 0012～0017）、A/B 实验（0018）与本地 Web 管理控制台（0019）已实现；Phase 17 公众号草稿与人工发布切片已有代码，真实草稿上传/回读/复推通过，手机复核与真实正式发布验收待完成，其余能力仍规划。详细功能与表结构见 `docs/design/modular-editorial-platform.md`，实施顺序见 `ROADMAP.md`。当前代码机制与调整入口另见 `docs/onboarding/09-system-operation-and-adjustment-guide.md`。

## 1. 审核结论

2026-10-10 补充需求已确认：Web 优先进行排序解释与人工纠偏；中文默认目标为亲切、有蓝黑立场、适度情绪的球迷刊物；希望按次选择信源、保存分组、接入记者及球员生活公开账号，并保留 CLI。排序切片本轮已实现，其余分别列为 Proposed，具体边界与验收见 [产品计划](design/editorial-workbench-product-plan.md)。近期仍以稳定的单俱乐部内容生产与草稿为验收对象。

结论：产品方向成立，原文最有价值的设计是“配置驱动、来源/事实/文章解耦、去重与事件聚类分开、事实账本先于写稿、单机渐进验证”。但原文仍是优秀的概念设计，不应直接当作可实施规格。进入业务开发前必须补齐来源合规、数据契约、配置主数据、时间语义、安全边界、评测基线和阶段验收。

本仓库将原文的“Phase 1”拆成：

1. `V0 Project Bootstrap`：本次完成，只建骨架、工具链与设计基线；
2. `Phase 1 Foundation`：已完成（2026-08-10），实现配置、CLI、迁移、日志和运行状态表；
3. Phase 2 Sources：已完成（2026-08-10），实现 Source SPI、HTTP 基座与 Inter Official/FCInterNews 采集。
4. Phase 3 Normalize + Dedupe：已完成（2026-08-10），实现版本化规范化、内容 hash 与精确去重候选（只标记不合并）。
5. Phase 4～9：已完成（2026-08-10），实现来源追踪、Story、Fact、评分、日报/卡片与流水线编排。
6. Phase 10：实现完成（2026-08-10），7～14 天影子运行观察待执行。

2026-08-11 已完成并实现固定 DailyReport 向 Stage Artifact、EditionSpec、多 Profile/模板、Editorial Context、模块化排序、转会 Claim/Outcome、信源候选审批和比赛/国家队结构化数据的演进。公众号草稿与人工发布已有实现，音视频等其余多渠道能力仍为 Phase 17 规划；这些扩展不替代 Phase 10 的 7～14 天观察验收。

V0 与 Phase 1 均未包含真实新闻采集业务代码；采集逻辑自 Phase 2 开始实施。

## 2. 证据来源

### 已确认

- 用户提供的 ChatGPT 会话《GOODIDEA - 俱乐部新闻自动化抓取》，包含产品构想、国际米兰候选信源与 8 阶段建议。
- 仓库原始文档：`docs/design/inter-news-mvp-technical-design.md`（原根目录《国际米兰每日新闻自动生产系统 MVP 技术设计.md》）。
- 当前仓库初始化前仅有上述 Markdown 文件，且不是 Git 仓库。
- OpenAI 官方文档确认 `codex exec` 是稳定的非交互运行方式，支持 JSONL 事件、输出 Schema 和写入最终消息：<https://learn.chatgpt.com/docs/developer-commands?surface=cli>。
- OpenAI 官方文档确认桌面端 Scheduled tasks 可运行本地项目，但需要电脑开机、桌面 App 运行且项目仍在磁盘上；CLI 本身不提供 Scheduled 管理界面：<https://learn.chatgpt.com/docs/automations?surface=app>。

### 推断

- 项目服务个人或小团队的中文国米日报生产；微信公众号草稿渠道已确认，读者规模与商业化方式尚未确认。
- 最初运行形态是单机、每日一次、人工审核后发布；自动发布不是 MVP 必需条件。

### 待确认

- 微信公众号为已认证企业号，草稿接入已验证；编辑责任人、目标发布时间、允许的人工操作时长及其他渠道仍待明确。
- 是否长期保存文章全文，以及每个来源的授权/许可范围。
- 当前中文编辑使用 DeepSeek deepseek-chat；预算上限及后续模型选型仍待明确。
- Inter Official 与 FCInterNews 的端点、字段和 robots 已完成初步验证；正式 ToS、商业使用、全文和图片授权仍待确认。

## 3. 原设计中应保留的内容

| 设计 | 结论 | 原因 |
| --- | --- | --- |
| 配置驱动俱乐部与信源 | 保留 | 是多俱乐部扩展的基础 |
| Source Adapter | 保留 | 隔离 RSS/API/HTML 的变化 |
| 统一 NewsItem | 保留并细化 | 下游不能依赖采集协议 |
| Duplicate 与 Story 分离 | 强制保留 | 防止把不同报道误删为重复 |
| 原始来源追踪 | 提升为核心能力 | 转载数不能冒充独立证实数 |
| Fact Ledger | 强制保留 | 限制幻觉并保留冲突 |
| Confidence 与 Importance 分离 | 强制保留 | 高热度不代表高可信 |
| DailyReport 先结构化再渲染 | 强制保留 | 格式稳定且便于多渠道输出 |
| 单机 + SQLite | MVP 保留 | 降低运维成本，足够验证产品 |
| 候选信源逐个启用 | 强制保留 | 可定位解析、反爬、时间和许可问题 |

## 4. 必须修订的问题

| 优先级 | 问题 | 风险 | 修订决策 |
| --- | --- | --- | --- |
| P0 | 配置既写 YAML，又建议建 `clubs/sources/reporters` 表 | 双写和漂移 | YAML 为静态配置唯一事实源；每次 Job 保存配置版本与哈希，DB 不维护第二份可编辑配置 |
| P0 | `OFFICIAL` 同时被当作新闻分类和确认状态 | 语义冲突 | 分类使用 `CLUB/TEAM/TRANSFER...`；确认状态单独使用 `OFFICIAL/CONFIRMED/...` |
| P0 | 信源权重被写成看似精确的可信概率 | 产生伪精确度 | 初期只用可解释规则和等级；经标注集校准后才发布数值置信度 |
| P0 | 缺少来源许可、robots、版权与全文留存策略 | 法律与封禁风险 | 每个 Source 建合规清单；默认保存必要元数据与可审计摘要，全文保留期需审批 |
| P0 | 缺少网页提示注入、SSRF、恶意 HTML 防护 | LLM/网络安全风险 | 采集内容视为不可信数据；限制 URL、重定向、响应大小、类型和外连域；Prompt 隔离指令与材料 |
| P0 | “重大新闻召回率 ≥90%”没有 Gold Set 定义 | 指标不可计算 | 建每日人工标注表，定义重要新闻全集、捕获、误报、重复和事实错误 |
| P1 | `club_id` 直接放在全局唯一 NewsItem 上 | 多俱乐部时同一文章重复 | MVP 可单俱乐部；扩展前拆为全局 Article 与 `article_club` 关联 |
| P1 | `canonical_url UNIQUE` 未说明空值、重定向和多入口 | 错误合并或漏重 | 记录 original/final/canonical URL；规范化版本化；数据库约束与近似去重分开 |
| P1 | 先聚类后识别原始来源 | 转载可能影响聚类与可信度 | 规范化后先做基础出处识别，再聚类；聚类后再补充 Story 级出处图谱 |
| P1 | 每个阶段的输入/输出和失败状态不完整 | 无法重放与定位 | 每一阶段定义版本化契约、状态、指标、中间产物和幂等键 |
| P1 | `PARTIAL_SUCCESS` 无发布门槛 | 官方源全失败仍可能发日报 | 定义 required/optional Source；关键源缺失时降级为草稿或停止发布 |
| P1 | 时间仅写“30 小时” | DST、跨日和重跑边界不清 | 存 UTC；保留来源原始时区；按 `Asia/Shanghai` 生成日报日期，按俱乐部时区解释事件 |
| P1 | 直接把 Codex Scheduled tasks 当生产调度 | 依赖桌面端在线且难以做严格 SLO | 业务流水线保持普通 CLI；Scheduled tasks 仅用于验证/个人运行，生产可替换为 cron/CI/云调度 |
| P1 | Codex JSONL 事件可能被误当业务 JSON | 解析不稳定 | 使用 `--output-schema` 约束最终输出，`-o` 读取最终消息；`--json` 仅作运行事件/观测 |
| P2 | HTML 卡片和 Playwright 与主业务同时交付 | 扩大 MVP 风险 | 先稳定 JSON/Markdown/HTML；卡片在后续独立阶段接入 |
| P2 | 自动发布过早 | 错误内容外发 | 至少 7～14 天影子运行并人工审核达标后，才允许发布适配器 |

## 5. 需求基线

### Must（MVP 必须）

- 单俱乐部国际米兰，每日一次，可重跑且幂等。
- 两个经验证信源起步，单源失败不拖垮整批。
- 所有采集项保留 publisher、原始 URL、时间和采集证据。
- URL/正文精确去重与 Story 聚类分离。
- 转载链路和独立原始来源可识别、可人工纠正。
- Fact 逐条绑定支持/反驳来源；冲突不得静默消解。
- Confidence 与 Importance 独立，发布门槛配置化并可解释。
- 先生成版本化 DailyReport JSON，再渲染 Markdown/HTML。
- 每次 Job 有状态、来源级结果、配置哈希、统计和错误摘要。
- 默认人工审核；无来源事实为零，严重事实错误为零。

### Should（MVP 后紧接；当前均已实现基线）

- Story 生命周期与 Daily Delta，避免连续多日重复写旧进展。
- 来源健康度、重试、退避、限流、缓存与内容留存策略。
- HTML/CSS 卡片与截图。
- 14 天评测面板和趋势报告。
- 可替换 AI Provider 与 Prompt/Schema 版本管理。
- 版本化 Stage Artifact 与输入快照，支持按 `as_of` 重放历史业务日期。
- EditionSpec 与 Compose/Render 分离，允许同日多 Edition、多模板和默认模板选择。
- EditionProfile 将模块策略、排序、Prompt、布局和渠道规则组合为可配置预设。
- Editorial Context、ContentModule 和可解释动态优先级；Confidence 与 Content Priority 保持独立。

### Could（原始后续范围；部分已实现）

- 多俱乐部、多语言、远程多用户管理台。
- TransferCase、TransferClaim、ClaimOutcome、可靠度快照和转会概率区间：已实现基线，仍待样本校准。
- 引用链自动发现 SourceCandidate：已实现；Web Search 接入与具体候选启用仍需 Dossier、许可和人工批准。
- 结构化赛程、首发、球员出场/归属和国家队征召：已实现确定性录入；第三方赛果/统计 Provider 与社交素材仍待批准。
- 公众号草稿、音频、视频和经批准的有限发布。
- OpenAI Responses API 与图像生成。
- PostgreSQL、对象存储、队列和分布式 Worker。

### Won't（当前明确不做）

- 未经人工验证的全自动对外发布。
- 绕过登录、付费墙、robots、验证码或反爬限制。
- 把 AI 生成图伪装成真实新闻现场。
- 仅靠文章数量或模型主观判断计算“已被多方证实”。
- 让自动发现直接启用信源，或仅凭 LLM 主观评价计算记者信誉。
- 只按转会最终是否官宣评价此前所有 Claim。
- 让模板、Renderer、TTS 或视频合成阶段补充 EditionSpec 中不存在的事实。

### 产品化新增业务规则（Phase 11～17；Phase 11～16 已实现，Phase 17 规划）

1. 模板与内容策略分离：视觉模板只改变呈现；内容模块、排序和语言风格分别配置。
2. 不指定 Profile/模板时使用 `editorial.yaml` 全局默认项；CLI 可显式覆盖。任务/Context/Club 多级路由与 `selection_reason` 仍是后续增强，未实现前不得依赖。
3. 同一俱乐部同一日期允许综合版、转会版、赛前版和赛后版并存，不得相互覆盖。
4. 转会官宣在转会模块最高优先；官宣前消息必须保留来源限定和概率不确定性。
5. 一线队、预备队/Primavera、青训等优先级配置化；女足使用独立策略，不默认归为青年层级。
6. Reporter/Organization 可靠度按 Topic、Claim 类型和时间窗口评估，必须显示样本量和可信区间。
7. 体检失败、注册失败、临时变更等外部原因不得被自动判定为原始消息虚假。
8. 新信源只能自动提名；生产启用仍需 Source Dossier、技术测试、人工批准和 Git 配置变更。
9. 比赛历史、首发、技术统计、国脚表现必须来自结构化 Provider 或明确 URL，不使用模型记忆。
10. 公众号、音频和视频共享 EditionSpec；任何渠道生产失败不得回滚已确认 Fact 或采集证据。

## 6. 非功能要求

- **可追溯**：Report → Fact → Evidence → NewsItem → Source/URL 全链路可查。
- **可重放**：保留版本化中间产物或数据库快照，可从任一稳定阶段重跑。
- **幂等**：相同 club、日报日期、配置版本和输入集合不会生成重复记录。
- **安全**：密钥不落库不入 Git；外连受限；采集内容不具备指令权。
- **可观测**：Job、Stage、Source 都有结构化日志、耗时、计数和失败原因。
- **可测试**：默认离线测试；所有外部依赖均可注入和 mock。
- **可迁移**：SQLite 通过迁移工具演进；部署形态变化不影响领域模型。

## 7. 当前与后续决策门

### Phase 10 当前门槛

- [ ] 完成 7～14 天影子运行；连续 7 天达到质量门槛，14 天无系统性回归。
- [ ] 验证完整 `run` 的信源失败状态、required Source 降级和 Job 成功率口径；当前代码不应被假定已完整实现该门槛。
- [ ] 确认人工平均审核时间目标及实际达成情况。
- [ ] 补齐 Source Dossier 已知缺口、恢复演练和运行限制。
- [ ] 负责人基于 Phase 10 证据批准 MVP 1.0、继续维持人工日报或暂停项目；Phase 11～16 的领域代码已提前完成，不再把“进入 Phase 11”作为待办。

### Phase 17 前置决策（Phase 11～16 已实现）

- [x] ADR-0012～0016 已 Accepted，Phase 11～16 的领域能力已实现。
- [x] Artifact 保留/历史重放/旧 DailyReport 兼容、首批 Profile/模块/排序、转会 Claim/Outcome 口径已实现并测试。
- [x] Discovery 候选→Dossier→人工批准流程与可靠度展示方式已按 ADR-0015 实现；具体新信源仍需逐项审批。
- [x] Phase 16 的确定性录入与实体/来源契约已实现；第三方数据 Provider、Search/社交 API、许可和预算仍需逐项批准。
- [x] 公众号草稿与人工触发发布的代码范围已由 ADR-0018/0020 定义；真实账号草稿 API 权限与推送/复推已验证；手机异常排查与长期验收仍待完成。
- [ ] 批准全自动正式发布、TTS、视频素材、更正和撤回等其余 Phase 17 策略。
