# 变更日志

## Unreleased

- 采集失败传播与发布降级（关闭 Phase 10 主要缺口）：`run` 内联采集 all-failed 时流水线在 `collect` 后终止、Job 记 `FAILED`；partial 失败 Job 记 `PARTIAL_SUCCESS`，`wechat` 末节点检测到本次运行有信源失败时自动跳过推送并在执行报告标注降级原因（人工 `wechat push` 不受限）；`auto_push` 开启但未配置密钥时改为静默跳过（对齐 ADR-0018 文档行为，此前会抛错记 Job FAILED）。`StageOutcome`/执行报告新增 `degraded/degraded_reason`。仍待实现：required Source 单独识别与 `DEGRADED` 状态。
- 根目录历史文档《国际米兰每日新闻自动生产系统 MVP 技术设计.md》移入 `docs/design/inter-news-mvp-technical-design.md`，并更新引用与 pre-commit 排除规则。
- 修复发布失败审计丢失：`wechat push`/`wechat publish` 在 CLI 与 Web 操作队列中失败时，`publication_records` 的 `failed/publish_failed` 记录此前会随事务回滚丢失；现在失败路径先提交审计再抛出错误（新增服务层回归测试）。
- 新增微信公众号正式群发（人工触发，ADR-0020）：`WechatClient` 接入 `freepublish/submit|get`；新增 `club-news wechat publish <edition-id>` 与 Web 能力 `wechat.publish`（能力映射 48→49），要求 Edition 已推草稿、已发布不可重复群发；`config/wechat.yaml` 新增 `publish_mode`（默认 `draft` 拒绝群发，人工改为 `manual` 才放行）与轮询参数；`publication_records.status` 扩展 `publishing/published/publish_failed`，文章 URL 写 `external_url`、`publish_id` 入 `payload`，无新迁移；流水线 `wechat` 节点仍只推草稿、永不自动群发。
- 新增微信公众号草稿箱对接：`config/wechat.yaml`（密钥只引用环境变量 `WECHAT_APP_ID`/`WECHAT_APP_SECRET`）、`club-news wechat preview|push|list|get|delete` 与 Web 控制台 `wechat.preview/push/list/delete`；`wechat/` 梅阿查信使模板确定性渲染 Edition，官方 API 上传图文/封面并新增/查询/删除草稿（只进草稿箱、不自动发布）；迁移 `0020` 新增 `publication_records` 幂等记录发布审计。
- `run` 流水线在 `cards` 后新增 `wechat` 末节点：`config/wechat.yaml` 的 `auto_push: true` 时，`report` 阶段兼容产出默认 Edition 并自动推送；管理控制台新增“公众号草稿”页面（`GET /api/v1/publications`，支持预览/推送/删除草稿）。
- 公众号草稿内容优化：
  - `compose`/`run` 支持 `--since-hours` 采集时间窗，Edition 与公众号草稿只纳入窗口内采集的 Story（与日报一致），不再混入窗口外旧闻。
  - 比赛日（post_match/matchday 生效）：比赛结果优先作头条，比赛中心/发布会/采访模块排在转会等模块之前；比赛类模块内部按“结果→事件/进球→球员反应→发布会→名宿/媒体言论”叙事阶段+原文发布时间排序。
  - 头条条目不再于来源模块重复出现（修复同一新闻在头条与正文模块重复的问题）。
  - 分类修正：转会/伤病/青训正文级弱信号词收紧（contract/deal/fee/agent/out/return/youth 等仅限标题），官方续约归官宣速递，标题“发言者：引语”模式归发布会/采访，历史/里程碑词补充（父子/父女等）。
  - 中文润色：提示词加入时间与时区规则（当地时间+北京时间换算）与球员通行译名词表，人名不再随意音译。
- 新增 `docs/INDEX.md` 文档索引（按读者/用途分组），README 增加文档入口链接。
- 新增编辑策略校准：`calibrate collect`（确定性采集人工纠偏信号与待完善的名宿/媒体言论）与 `calibrate propose`（LLM 生成调整提案，确定性校验，**不自动改配置**；review 后手工改 YAML 或转 `experiment --override` 做 A/B 再裁决写回）。 ADR-0019。
- 日报时间窗：`run`/`report` 只纳入采集时间落在 `--since-hours`（默认 `app.job.lookback_hours`）窗口内的 Story，各栏目内按新闻原始发布时间倒序排列。
- 内容工作台 Story 列表新增原始发布时间与采集时间，按原文发布时间倒序（无发布时间时按采集时间倒序兜底）。
- 信源视图在来源卡片展示最新一次健康检测时间（`source_health_snapshots.created_at`），无快照时显示“暂无快照”。
- 内容工作台列表布局优化：加宽列表列、标题两行截断、元信息自动换行、取消选中态横向溢出；Story 行展示翻译状态。
- Story 列表默认只显示可发布 Story，新增过滤条件（全部/可发布/已翻译/未发布，`GET /api/v1/stories?scope=`）；发布层级与翻译状态用颜色徽标区分。
- 信源页新增「测试」（`source.test` 单次真实抓取不落库）与「生成健康快照」（`health.compute`）按钮；操作提交后自动刷新当前页数据。

## 0.11.0（2026-08-13）

- 集成本地 Web 管理控制台：React 19 + TypeScript + Vite SPA，由 `club-news web` 与 FastAPI 同源托管，默认只监听回环地址。
- 映射原有 44 个 CLI 叶子能力和 13 个流水线节点；提供总览、运行/节点契约、Story→Fact→Evidence、Edition/Artifact、信源、转会、比赛、质量/实验、配置与操作队列视图。
- 迁移 `0019` 新增 `operation_requests/operation_events/audit_events`；单 Worker 持久化队列支持幂等键、重启恢复、RBAC、SSE 事件和操作审计。
- Artifact 只能按数据库 ID 并在 `outputs` 根目录内解析；配置展示脱敏且只读，修复 `min_shared_tokens/max_tokens` 被宽泛 token 规则误脱敏的问题。
- `run` 的 progress、cards 和 execution report 输出路径改用 `club_id`，移除 `inter` 硬编码且保持 Inter 现有路径兼容。
- Phase 17 未进入实施；required Source/DEGRADED、dry-run 文件副作用和 report/cards 重复渲染仍保留为 Phase 10 已知边界。

## 0.10.1（2026-08-11）

- 实验模式自动对比报告：`experiment run` 自动生成 `outputs/<date>/<club>/experiments/<id>/comparison.md`；`experiment report` 可随时重新生成。
- 报告含：实验/快照/覆盖参数、双方 Edition 与规则版本、模块数与条目数、头条对比、逐模块“仅 variant/仅 base/顺序变化”差异，以及人工裁决勾选表单。
- 版本升至 `0.10.1`；测试 114→116（新增对比差异识别与报告生成测试）；Ruff/mypy/pre-commit 全绿。

## 0.10.0（2026-08-11）

- 首个自我进化能力：A/B 权重实验模式（迁移 `0018` `experiment_runs`）。
- `club-news experiment run --override "ranking.weights.base_importance=0.30,..."`：同一输入快照产出 base/variant 两份 Edition，规则版本并存、可回放对比。
- `club-news experiment list / decide [--write-back]`：人工裁决胜者；`--write-back` 将胜者权重写回 `config/ranking.yaml`（原文件备份 `.bak-<id>`，不自动提交）。
- 参数覆盖机制 `apply_param_overrides`：点分路径覆盖、覆盖后重新校验、不修改原配置；支持数值/布尔。
- 版本升至 `0.10.0`；测试 111→114（新增 3 个实验模式测试）；Ruff/mypy/pre-commit 全绿。

## 0.9.0（2026-08-11）

- Phase 16 完成：迁移 `0017` 新增 `fixtures/lineups/player_appearances/squad_memberships/national_team_callups`；`config/match.yaml`。
- `club-news match add-fixture|add-lineup|add-callup|add-squad|list`：赛程/名单/征召幂等写入，赛程修订不产生重复。
- Context 赛程驱动：开球前/进行中/完赛分别触发 pre_match/matchday/post_match；国脚征召触发 international_break。
- 国脚模块只包含 `squad_memberships` 有效成员；阵容/出场带来源 URL 可追溯。
- 版本升至 `0.9.0`；测试 107→111（新增 4 个 Phase 16 测试）；Ruff/mypy/pre-commit 全绿。

## 0.8.0（2026-08-11）

- Phase 15 完成：迁移 `0016` 新增 `source_candidates/source_candidate_evidence/source_health_snapshots/reliability_snapshots`。
- 信源发现：`club-news discovery scan|list|add|approve`；自动扫描只产生候选，审批必须 Dossier，绝不自动启用生产采集。
- 抓取健康度：`club-news health` 按 source_runs 生成成功率/延迟/连续失败/新鲜度快照，与内容可靠度分表。
- 可靠度：`club-news reliability` 按 (subject, topic, claim_type, window) 带先验 Beta 更新；中性 Outcome 不计样本；展示样本量、Wilson 区间与漂移，样本不足显示 insufficient；信誉变化全部可追溯到 Claim Outcome。
- 新增 `config/reliability.yaml`；ADR-0015 转 Accepted；版本升至 `0.8.0`；测试 103→107（新增 4 个 Phase 15 测试）；Ruff/mypy/pre-commit 全绿。

## 0.7.0（2026-08-11）

- 修复 edit 可靠性：OpenAI 兼容后端增加 3 次重试（带/不带 response_format、退避），`_parse_json` 兼容代码围栏与尾注，`ai.yaml max_tokens` 提升到 8192。
- edit 单篇归因：失败不中断整体，失败 Story 标记 `edit_status=error` 并返回失败详情；全部失败时抛聚合错误。
- `run` 流水线接入 Phase 13 阶段：新增 `classify → context → rank`（在 score 之后、edit 之前），解决 Story 重建清空分类/排序的问题；全量 run 现为 13 个节点。
- 分类质量：改为标题优先、正文仅用于强信号类别；转会补充意语关键词（accordo/intesa/offerta/trattativa 等），match 去掉裸 `match` 词。
- Profile 差异化：`EditionProfileConfig.module_capacity` 决定内容模块保留与容量，`transfer-radar` 不再输出 match/academy/player-life 等模块。
- 事实抽取规则扩展：新增转会/伤病/比赛类别规则与同源去重，避免规则叠加产生伪冲突。
- 中文润色模型从 `deepseek-v4-flash` 切换为 `deepseek-chat`（V3 非推理模型）：同 key 可用，JSON 稳定、速度更快；实测 19 篇 54s 全部翻译成功、质量良好。
- 版本升至 `0.7.0`；测试 97→103（新增 edit 归因/重试解析/新规则/Profile 容量测试）；Ruff/mypy/pre-commit 全绿。

## 0.6.0（2026-08-11）

- Phase 14 完成：迁移 `0015` 新增 `transfer_cases/transfer_claims/transfer_claim_evidence/transfer_claim_outcomes/transfer_probability_snapshots`。
- 新增 `config/transfers.yaml`（Claim 关键词、阶段映射、概率模型）与 `club-news transfer / transfer-outcome` 命令。
- 确定性 Claim 抽取：转载按 origin reporter 合并，四篇同一记者只计一个独立 origin；Case 阶段按 rumo→contact→negotiation→bid→agreement→travel_medical→signed→official 演进，负面/外因中止为终态。
- Outcome 人工核验支持八类；`aborted_external`/`changed_after_report` 不进入负面惩罚；无法核验的 Claim 不自动计错。
- 概率快照追加写，保存 feature breakdown、模型版本与证据截止，可回放解释；官宣终态不再输出区间。
- `rank` breakdown 增加转会 Case/阶段/Claim 数引用；真实数据抽取到 Diaby Case（45% [30%–60%]）。
- ADR-0014 转 Accepted；版本升至 `0.6.0`；测试 92→97（新增 5 个 Phase 14 测试）；Ruff/mypy/pre-commit 全绿。

## 0.5.0（2026-08-11）

- Phase 13 完成：迁移 `0014` 新增 `story_classifications/editorial_contexts/rank_decisions/review_actions`。
- 新增 `config/classification.yaml`（类别/球队范围）、`config/contexts.yaml`（10 个可叠加 Context 与信号）、`config/ranking.yaml`（P0～P3/HOLD、八项分项权重、强规则）。
- 新增 `club-news classify/context/rank/review` 命令；`compose` 在存在排序时按内容模块编排（头条守卫禁止低可信传闻进入事实型头条），空模块不输出；无排序时保留旧兼容路径。
- Story 分类按配置关键词与 Source `authority` 角色确定性生成；Context 支持 `--override` 人工覆盖并保留操作者/原因审计。
- 人工 hide/pin/boost/demote/change_module 形成 `review_actions` 并可参与重排；RankDecision 保存分项、权重、强规则命中与规则版本。
- ADR-0013 转 Accepted；版本升至 `0.5.0`；测试 88→92（新增 4 个 Phase 13 测试）；Ruff/mypy/pre-commit 全绿。

## 0.4.0（2026-08-11）

- Phase 11 完成：迁移 `0013` 新增 `input_snapshots` 固定输入快照；`compose` 支持 `--input-snapshot/--as-of/--input-run` 历史重放；Artifact DAG（快照→Edition→Render）与保留清理策略；同日多 Profile 并列；同一身份幂等复用 Edition。
- Phase 12 完成：`config/editorial.yaml` 注册 EditionProfile（`daily-default`、`transfer-radar`）与渲染模板（`daily-clean`、`inter-navy`）；`config/prompts.yaml` 升级为 Prompt 注册表（`polish.zh.v1`）；`compose`/`render` 严格分离，模板只表达不携带事实；渲染清单 `manifest.json`；`report` 保留为旧日报+默认 Edition 兼容入口。
- 官方来源判定从硬编码 `inter_official_news` 改为 Source `authority` 角色；中文润色系统 Prompt 迁入注册表，代码保留回退默认。
- 新增 `club-news snapshots` 命令；版本升至 `0.4.0`；ADR-0012 转 Accepted，新增 Accepted ADR-0016。
- 测试 82→88 个（新增 Phase 11 重放/as_of/多 Profile/DAG 清理与 Phase 12 多模板/Prompt/配置校验测试）；Ruff/mypy 全绿。

## 0.3.1（2026-08-11，文档规划）

- 新增 `docs/design/modular-editorial-platform.md`：详细设计 Stage Artifact、EditionSpec、多 Profile/模板、Context、模块、动态排序、转会 Claim/Outcome、可靠度、Discovery、比赛/国家队数据、音视频、审核与发布。
- 新增 Proposed ADR-0012～0015，明确阶段契约、情境排序、转会可靠度和信源发现审批边界。
- 将 `ROADMAP.md` 的 V1/V2 拆为 Phase 11～17，逐阶段列出前置决策、节点任务、表/配置影响和退出条件。
- 重写 `docs/EVOLUTION_PLAN.md`，调整为“先内容契约与多模板，再情境/情报，最后渠道生产”。
- 同步架构、需求审核、运行手册、评测/Source Dossier 模板、README、AGENTS 和 onboarding；修复迁移版本、edit 阶段及 V0/未实现等过期表述。

## 0.3.0（2026-08-10/11）

- 新增采集进度：`progress.json` 实时写入 + `club-news progress` 查看。
- 新增公众号/视频演进计划：`docs/EVOLUTION_PLAN.md`。
- 新增业务流程图与数据流程图：`docs/architecture.md`。
- 日报输出改为国际米兰黑蓝主题。
- 业务代码补充简洁中文注释。
- 新增 edit 中文编辑/润色环节, 日报补充正文与附加信息(迁移 0011)。
- 中文润色支持多后端: Mock / Codex CLI / OpenAI 兼容 API(DeepSeek/Kimi)。
- 接入 DeepSeek 中文润色（deepseek-v4-flash）并启用完整翻译。
- Phase 11 MVP：StageArtifact DAG 与 EditionSpec（compose/render）。
- Phase 4～10 功能交付：来源追踪、Story、Fact、评分、日报、卡片、编排、评测。

## 0.2.0（2026-08-10）

- Phase 3：版本化规范化、内容 hash、精确去重候选。

## 0.1.0（2026-08-10）

- Phase 1/2：配置、SQLite 迁移、采集框架与 Inter/FCInterNews 适配器。

## 0.0.0（2026-08-10）

- V0：工程初始化、文档与 CI。
