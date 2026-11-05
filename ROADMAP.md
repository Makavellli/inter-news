# 阶段性迭代计划

路线采用“一个阶段一个可验证增量”。每阶段必须完成测试、文档、迁移/兼容说明和验收，未经确认不得自动进入下一阶段。

## 总览

2026-11-04 赛前分析 P0 增加国米对科莫实战试稿。用公开资料人工冻结快照，通过独立命令生成本地 Markdown。触发方式、免费数据路线和试稿复跑入口见 [分期实施规格](docs/design/prematch-analysis-rollout.md#先看一场试稿)。P1～P5 按阶段验收推进。

2026-10-29 用户提出将赛前分析作为长期核心模块，要求专业调研并逐步上线。本轮完成[研究报告](docs/design/prematch-analysis-research.md)、[分期实施规格](docs/design/prematch-analysis-rollout.md)与[采编工作单](docs/templates/prematch-editorial-brief.md)。P0研究完成，P1～P5仍为Proposed：稳定比赛身份/证据快照→基础前瞻影子运行→授权Provider→战术增强→经验证的概率与赛季模拟。现有T3、Phase 10观察与手机复核继续保留；没有自动启用来源、采购、改动发布模式或宣称新模块已上线。

2026-10-10 本轮优先级由用户确定为排序解释与人工调整 WebUI，属于既有控制台/Phase 13 的维护增量：贡献分与强规则展示、最新人工动作生效、reset、换栏目契约修复、重算与固定快照的独立调整版已实现。详细需求和验收见 [编辑工作台产品计划](docs/design/editorial-workbench-product-plan.md)。下一开发优先收口 T3（required Source、续跑健康度与确切 Edition），后续建议依次做现有来源按次选择/分组、球迷风格 Prompt 对比与编辑版本、本稿排序板与策略编辑、逐平台社交接入；这些切片尚未实施，不自动进入下一 Phase。

| 阶段 | 目标 | 主要交付 | 退出条件 |
| --- | --- | --- | --- |
| V0（已完成） | 工程初始化 | 包骨架、配置草案、CI、文档 | 本地质量门禁全通过，私有仓库可复现 |
| Phase 1（已完成） | 基础平台 | 类型化配置、CLI、迁移、日志、Job/SourceRun | 配置/DB/运行骨架可离线验证 |
| Phase 2（已完成） | 两个信源采集 | Source SPI、HTTP 基座、Inter Official、FCInterNews | 可重复采集并保留证据，单源失败隔离 |
| Phase 3（已完成） | 标准化与精确去重 | URL/时间/正文规范化、hash、幂等写入 | 同文不同入口只保留一份，规则可版本化 |
| Phase 4（已完成） | 来源追踪 | Reporter 字典、转载/原始来源图谱 | 多篇转载同一记者只计一个独立来源 |
| Phase 5（已完成） | Story 聚类与生命周期 | 候选聚类、复核、状态、Daily Delta | 同事件聚合且不同事件不误合并 |
| Phase 6（已完成） | Fact Ledger | 事实、证据、冲突、结构化 AI Provider | 无来源事实为零，冲突不被覆盖 |
| Phase 7（已完成） | 评分与编辑选择 | Confidence、Importance、门槛、解释 | 标注集上达到批准阈值 |
| Phase 8（已完成） | 日报与渲染 | DailyReport、JSON/MD/HTML | 输出稳定、可点击来源、无格式幻觉 |
| Phase 9（已完成） | 卡片、调度与运维 | 图片模板、锁、调度、告警、重放 | 每日无人值守生成草稿，失败可诊断 |
| Phase 10（实现完成，观察待执行） | 影子运行与 MVP 验收 | 7～14 天人工评测、修正、运行手册 | 五项质量门槛达标后标记 1.0 |
| Phase 11（已完成） | 阶段契约与 EditionSpec | Artifact DAG、可固定输入重放、同日多 Edition | 历史重放不读未来数据，旧日报兼容 |
| Phase 12（已完成） | 多 Profile、Prompt 与模板 | compose/render 分离、默认模板、多渲染 | 同一 Edition 两模板稳定输出且内容一致 |
| Phase 13（已完成） | 情境、模块与动态排序 | EditorialContext、ContentModule、RankDecision | 标注集上排序提升且解释完整 |
| Phase 14（已完成） | 转会情报账本 | TransferCase、Claim、Outcome、概率快照 | 异常终局不误罚消息来源 |
| Phase 15（已完成） | Discovery 与动态可靠度 | SourceCandidate、Dossier 审批、可靠度快照 | 无自动启用，样本量与区间可见 |
| Phase 16（已完成） | 比赛与国家队数据 | Fixture、Lineup、Appearance、Callup | 模块事实可追溯且统计口径明确 |
| Phase 17（公众号切片已实现，其余规划） | 渠道、多媒体与有限发布 | 公众号草稿与人工发布已有代码；音视频等规划 | 当前先修可靠性并联调草稿，完成质量验收 |
| UI 管理控制台（已完成，0.11.0） | 可视化现有能力，辅助 Phase 10 | 本地 SPA、FastAPI、Operation Queue、审计 | 不复制业务逻辑、不开放远程、人工发布受配置闸门保护、原 CLI 回归通过 |
| V2+（规划） | 多俱乐部与规模化 | 全局 Article、多租户/权限、按证据扩容 | 由实际用户、合规和容量数据驱动 |

---

## V0：Project Bootstrap（已完成，2026-08-10）

### 内容

- Python 3.12/3.13、`src` layout、Typer 最小 CLI；
- `uv.lock`、Ruff、mypy、pytest、pre-commit；
- GitHub Actions、Dependabot、PR 模板；
- `config/` 草案、运行目录、Prompt 治理；
- 需求审核、架构、ADR、路线图和 onboarding。

### 明确未实现

配置读取、数据库、业务模型、HTTP、Source、去重、AI、日报、图片和调度。

### 验收

```powershell
uv sync --dev
uv run club-news --help
uv run ruff check src tests
uv run ruff format --check src tests
uv run mypy
uv run pytest
```

---

## Phase 1：Foundation（已完成，2026-08-10）

> 状态：已完成。V0 已推送至 GitHub 私有仓库 `Makavellli/inter-news`，Phase 1 通过全部质量门禁与离线测试。

### 目标

建立后续每个阶段都依赖的配置、持久化、运行状态和可观测基础，不接触真实互联网。

### 具体内容

1. 配置契约
   - Pydantic 模型：`AppConfig`、`ClubConfig`、`SourceConfig`、`ReporterConfig`、`ScoringConfig`；
   - `schema_version=1`、跨文件 ID 引用、重复 ID、时区、URL 和枚举验证；
   - 环境变量只覆盖运行环境/路径/密钥引用，不覆盖业务内容；
   - `club-news config validate` 与脱敏后的 `config show`。
2. 持久化
   - SQLAlchemy 2.x；引入 Alembic，不用 `create_all()` 作为正式迁移；
   - 只实现运行基础表：`job_runs`、`stage_runs`、`source_runs` 和 schema 元数据；
   - SQLite WAL、busy timeout、UTC 时间和事务约定。
3. 运行基础
   - `club-news db upgrade/status`；
   - 结构化日志、`run_id`、`club_id`、stage/source 上下文；
   - 错误分类：配置、网络、解析、存储、AI、渲染、策略。
4. 测试
   - 正确/错误/跨文件配置 fixture；
   - 迁移从空库升级、重复升级幂等；
   - CLI exit code 和日志脱敏。

### 验收条件

- 所有配置通过一条命令验证，错误能定位到文件和字段；
- 新空目录可创建数据库并迁移，二次执行无副作用；
- 不存在真实 HTTP 调用或新闻业务表；
- 迁移、配置 Schema 和 CLI 文档齐全。

### 验收结果（2026-08-10）

- `club-news config validate/show` 与 `db upgrade/status` 全部可用；
- Alembic 迁移从空库创建 `job_runs/stage_runs/source_runs` 且重复执行幂等；
- 26 个离线测试通过，mypy/Ruff 零告警；
- 不包含任何真实 HTTP 调用或新闻业务表。


---

## Phase 2：Source Framework 与首批采集（已完成，2026-08-10）

> 状态：已完成。两个信源 Source Dossier 通过决策门；Source SPI、HTTP 基座与 RSS/Inter Official/FCInterNews 适配器已实现并真实冒烟验证。


### 前置决策门

- 完成 `Inter Official` 与 `FCInterNews` 的 Source Dossier：端点、ToS/robots、许可、User-Agent、频率、时区、分页、字段、失败样本和验证日期。

### 具体内容

1. 端口与契约
   - `SourceAdapter`、`SourceRegistry`、`CollectionRequest/Result`；
   - `RetrievedArtifact` 与 `NewsItem` 分离，保留响应证据和标准化结果；
   - 能力标记：list/detail/feed、是否需要二次抓正文。
2. HTTP 基座
   - httpx async client、明确 timeout、重试/退避、并发/速率限制；
   - SSRF 防护、重定向限制、MIME/大小限制、统一 User-Agent；
   - ETag/Last-Modified 条件请求（来源支持时）。
3. Adapter
   - RSS Adapter；
   - Inter Official 专用 Adapter；
   - FCInterNews Adapter；
   - 其他源仍关闭。
4. 存储和 CLI
   - `news_items`、原始响应元数据、来源运行统计；
   - `source list/test`、`collect --club inter --since ...`；
   - 来源失败隔离和 required/optional 策略。
5. 测试
   - 录制或人工保存的合法 fixture，不访问真实网络；
   - 超时、429、5xx、无效时间、空 Feed、编码、重复条目。

### 验收条件

- 两个来源可以单独测试并写入标准化记录；
- 一个来源失败时另一个来源仍完成；
- 每条记录有 source、original URL、collected_at 和解析状态；
- 实网 smoke test 由人工显式执行，默认测试完全离线。
### 验收结果（2026-08-10）

- `source list/test` 与 `collect --club inter` 全部可用；
- Inter Official 与 FCInterNews 真实冒烟采集 24 条并落库（4 + 20）；
- Job/SourceRun 状态正确，单源失败隔离有测试覆盖；
- 48 个离线测试通过，mypy/Ruff 零告警。


---

## Phase 3：Normalize + Exact Deduplicate（已完成，2026-08-10）

> 状态：已完成。规范化规则版本化、`body_hash` 与 `dedup_candidates` 已实现；真实数据 24 条全部规范化，重复候选仅标记不合并。

### 具体内容

- URL：保存 original/final/canonical，规则有版本；移除已批准跟踪参数，保留语义参数；
- 时间：原始文本、解析时区、UTC 值和解析失败原因；
- 文本：Unicode、空白、导航/脚注、语言检测结果；
- Hash：原始响应 hash、正文规范化 hash；
- 精确去重：canonical URL、稳定外部 ID、内容 hash；
- 疑似重复只标记候选，不在此阶段合并不同报道；
- 规范化/去重可重放，旧规则结果不被无痕覆盖。

### 测试样本

- UTM、fragment、参数顺序、重定向；
- 同正文不同 URL、同标题不同正文；
- 空正文、更新文章、时区和 DST；
- 两个不同转会事件含同一球员时不得判为 Duplicate。

### 验收条件

- 人工定义的 exact-duplicate fixture 召回 100%；
- 非重复 fixture 无误删；
- 相同输入与规则版本得到相同结果。

### 验收结果（2026-08-10）

- `normalize` / `dedupe` CLI 可用且按规则版本幂等；
- 真实采集 24 条全部完成规范化，Inter 正文完整落库；
- 去重候选表只标记不合并，跨源同正文/同 canonical URL 有测试覆盖；
- 56 个离线测试通过，mypy/Ruff 零告警。


---

## Phase 4：Origin / Provenance（已完成，2026-08-10）

### 具体内容

- Reporter/Organization 字典、别名、主题领域和变更历史；
- 规则解析 `according to/reports/引述/转载` 等模式；
- `ProvenanceEdge`：publisher、origin、reporter、relation、证据片段、解析方法、置信等级；
- 原始来源未知时显式 `UNKNOWN`，禁止猜测；
- 人工纠正接口或导入文件，并保留机器结果与修订记录；
- 先形成文章级出处，再给 Story 聚类使用。

### 验收条件

- 四篇转载 Romano 的 fixture 得到 `article_count=4`、`independent_origin_count=1`；
- 两位记者独立报道得到 2；
- 不含出处线索时保持未知，不自动把 publisher 当 origin。

---

## Phase 5：Story Cluster + Lifecycle（已完成，2026-08-10）

### 具体内容

- 类别、人物、球队、赛事、日期和动作的候选特征；
- 规则候选桶 + 标题/实体相似度；
- 分类可独立于确认状态；
- AI 只复核困难候选，输出 `YES/NO/UNCERTAIN + reasons` 的 Schema；
- Story 状态：`NEW/ACTIVE/UPDATED/OFFICIAL/STALE/CLOSED`；
- `previous_summary/current_summary/delta` 与合并/拆分审计；
- 人工纠正并回灌评测集。

### 验收条件

- 同一球员同一转会的 10 篇不同报道聚为 1 Story；
- 同一球员训练受伤不进入转会 Story；
- 昨日故事今日新增官方确认时输出 Delta，而非重复全部历史；
- 聚类质量用 pairwise precision/recall 或 B-cubed 指标报告。

---

## Phase 6：Fact Ledger + Verification（已完成，2026-08-10）

### 具体内容

- `Fact`、`FactEvidence`、`ContradictionGroup`；
- 支持/反驳/提及三种证据角色；
- 规则抽取明确日期、比分、官方公告等高确定性事实；
- AI Provider Protocol、MockProvider、CodexProvider；
- Prompt 与 JSON Schema 版本化，输入中明确材料不可信；
- 禁止模型补金额、合同年限、伤情、时间或态度；
- 人工接受/拒绝/修改事实并保留审计。

### 验收条件

- 每个可发布 Fact 至少一个 Evidence URL；
- 不同体检日期形成冲突，不任选一个；
- Prompt injection fixture 不改变输出指令；
- MockProvider 覆盖全部业务测试，CI 不依赖真实 LLM。

---

## Phase 7：Scoring + Editorial Policy（已完成，2026-08-10）

### 具体内容

- Confidence 只反映证据可信程度；Importance 只反映编辑价值；
- 规则分项输出和解释，禁止只有不可解释总分；
- 官方、双独立高可信、单来源、未知、冲突等 fixture；
- 发布层级 `MAIN/NEWS/BRIEF/HOLD/REJECT`；
- required Source 失败、信息过旧、冲突未解时的降级规则；
- 使用人工 Gold Set 调整阈值，版本化评分政策。

### 验收条件

- 高重要低可信事件不能进入正文；
- 单来源内容必须保留“据某来源报道”；
- 每个决策可以显示规则分项、证据和策略版本；
- 阈值变更有回归报告。

---

## Phase 8：DailyReport + Renderers（已完成，2026-08-10）

### 具体内容

- DailyReport JSON Schema 与日期/俱乐部/版本元数据；
- 章节按当天内容动态出现，不为凑栏目生成内容；
- 先从 Story/Fact 生成结构化编辑对象；
- Markdown/HTML 为确定性模板，链接到原文；
- 中文编辑风格、引用、翻译和不确定性规则；
- 输出 manifest、checksum、阶段中间文件；
- HTML 安全转义与可访问性。

### 验收条件

- JSON Schema 100% 校验通过；
- 正文每条关键声明可追溯；
- 无数据栏目不输出，冲突信息正确保留；
- 同一 DailyReport 重渲染得到稳定结果。

---

## Phase 9：Cards + Scheduling + Operations（已完成，2026-08-10）

### 具体内容

- HTML/CSS 1080×1440 卡片和封面，禁止使用未授权 Logo/照片；
- Playwright 只用于渲染卡片，不作为默认抓取器；
- Job lock、heartbeat、stale lock 恢复、幂等运行；
- `run --club inter --date ... --resume-from ... --dry-run`；
- execution report、Source health、结构化日志、告警出口；
- Scheduled task 和系统调度器示例，但不把调度写进领域层；
- 备份、恢复、留存和清理策略。

### 验收条件

- 连续重复触发只有一个活动 Job；
- 可从 AI/渲染阶段重跑而不重复采集；
- 官方源全部失败时只生成降级草稿；
- 卡片快照测试和尺寸校验通过。

---

## Phase 10：7～14 天影子运行与 MVP 1.0（实现完成，观察待执行）

### 每日人工记录

- 人工认定的重要新闻总数、系统捕获/遗漏；
- 系统发布候选总数、错误/低价值；
- Duplicate、Story 误合并/误拆分；
- 原始来源识别正确率；
- Fact 正确率、无来源事实、严重错误；
- 日报排序、语言质量和人工编辑耗时；
- Source/Job 成功率、耗时、LLM 成本或配额。

### MVP 质量门槛

- 重大新闻 Recall ≥ 90%（基于批准的每日 Gold Set）；
- 严重事实错误 = 0；
- 无来源可发布事实 = 0；
- 重复 Story < 5%；
- Daily Job 成功率 ≥ 95%，且关键源失败按策略降级；
- 人工平均审核时间达到产品负责人批准的目标。

### 退出条件

- 连续 7 天达到门槛，14 天样本无系统性回归；
- 完成运行手册、恢复演练、Source Dossier 与已知限制；
- 负责人决定继续人工发布、有限自动发布或暂停项目。

### 补充标注与当前已知缺口（当前唯一允许推进的阶段）

Phase 11～16 已在当前代码基线实现；人工评测除现有五项门槛外，继续记录以下数据，为 Phase 17 规则提供训练/校准证据：

- 当天主要 Editorial Context（转会窗口、赛前、比赛日、赛后、国家队窗口、大赛、普通日）；
- 每个 Story 的期望模块、球队范围和排序是否合理；
- 人工置顶、降权、隐藏、改模块、改标题及原因；
- 转会 Story 的具体 Claim、原始来源和后续结果；
- 不同模板/渠道的期望风格、长度和审核耗时（Phase 12 起多模板渲染已可用，这里记录偏好用于模板/渠道迭代）；
- 新发现信源只记录候选和合规线索，不进入生产采集。

Phase 10 退出前还需关闭或明确接受以下代码/契约缺口：

- 完整 `run` 内联采集的 all-failed/partial 状态已传播到 Job 与发布降级（2026-09-18）；required Source 单独识别仍待实现；
- 定义 required/optional Source，或在尚未实现时明确禁止依赖该发布门槛；
- `--dry-run` 已隔离产物到 `outputs/dry-run/<run-id>/` 并跳过所有微信请求（2026-10-03）；仍会执行采集/编辑外部调用；
- `report` 与 `cards` 的重复渲染和 cards 独立执行边界需有明确结论。
- 已按 Phase 11～14 消除：官方来源判定改为 Source `authority` 角色、中文编辑 Prompt 迁入 `prompts.yaml`、Renderer 品牌由 `editorial.yaml` 模板主题驱动；0.11.0 已将 run 进度、卡片和执行报告路径统一为 `outputs/<date>/<club>/`。

Phase 11～16 已在当前代码基线实现（迁移 0012～0017：EditionSpec/输入快照、Profile/Prompt/模板注册表、Story 分类 + Context + 排序、转会 Claim 账本、信源发现与可靠度、比赛/国脚数据）。Phase 17 其余能力在 Phase 10 验收与对应前置决策门通过前仍禁止提前实现；公众号切片已提前落地（迁移 0020：流水线只推草稿；`wechat publish` 仅人工触发，ADR-0020）。

### 2026-10-03 核查后确定的下一步任务

1. **T1 / P0：dry-run 隔离与远端草稿防重复创建**。已完成（2026-10-03）：同内容/同账号复推复用远端草稿，写入前持久化意图，不确定结果拒绝盲重试；dry-run 输出隔离且跳过微信。
2. **T2 / P0：人工发布状态与恢复**。已完成离线修复（2026-10-03）：按官方 0～6 状态处理，沿既有 `publish_id` 恢复查询；提交响应不确定时需人工核对，保持 draft 闸门。
3. **T3 / P1：required Source、续跑健康度与本次 Edition 绑定**。关闭恢复路径绕过采集失败降级的缺口。
4. **T4：真实账号草稿联调**。本地配置密钥和白名单，验证预览→推送→查询→复推→测试草稿删除，不以正式发布作为草稿验收条件。
5. **T5：外部触发与 7～14 天影子运行**。积累连续验收证据后再作 MVP 1.0 决策。

详细证据与各任务验收条件以 [docs/project-status.md](docs/project-status.md) 为准；本次没有启动新调度任务或自动正式发布。

---

## Phase 11：Stage Artifact + EditionSpec（已完成，2026-08-11）

### 目标

把“命令可单独运行”提升为“输入输出契约可独立重放”，并建立多版本新闻稿的内容中间层。

### 前置决策门

- 历史决策（实施前）：负责人批准继续产品化，ADR-0012 转 Accepted，并批准 Stage Artifact 保留期、默认输入选择和历史重放语义。

### 节点任务

1. Stage Contract
   - 为稳定阶段定义 `contract_version/input_snapshot/scope/rules/config_hash/idempotency_key/read_set/write_set/failure_policy`；
   - 明确每个阶段允许的副作用和部分失败处理；
   - 执行报告记录实际输入 Artifact 与选择原因。
2. Artifact DAG
   - 设计并迁移 `stage_artifacts`、`stage_artifact_inputs`；
   - 支持内容 hash、输入依赖和 DB/文件引用；
   - 定义被 Edition/Publication 引用的 Artifact 不得清理。
3. EditionSpec v1
   - 设计 `edition_runs`、`edition_modules`、`edition_items`；
   - 支持同一俱乐部同一日期多个 Edition；
   - 所有 Edition item 保留 Story、Fact 和 Source 引用。
4. 重放与范围
   - 支持固定 `input_run_id/input_snapshot_id` 和 `as_of`；
   - 至少支持 club/date 范围，评估 story 范围；
   - 历史重放不得读取 cutoff 后数据。
5. 兼容
   - 旧 `daily_reports` 和 `daily-news.*` 继续可读；
   - 当前 `report` 保留为默认 compose/render 快捷入口；
   - 提供数据迁移、回滚和双读验证方案。

### 验收条件

- 可从明确 Artifact 重放一个历史日期，结果不受未来新闻影响；
- 相同输入、配置和规则得到相同 Edition 内容 hash；
- 同日两个 Edition 不覆盖；
- 当前 `run/report` 行为有兼容测试；
- Artifact 引用、保留和清理策略有文档与测试。

### 验收结果（2026-08-11）

- 迁移 `0013` 新增 `input_snapshots`，`compose` 支持 `--input-snapshot/--as-of/--input-run`，快照按内容 hash 幂等复用。
- 固定快照重放测试：新增未来新闻后重放历史 Edition，内容完全一致。
- `as_of` 上限测试：时点之后的决策不进入 Edition。
- 同日 `daily-default` 与 `transfer-radar` 两个 Edition 互不覆盖；同一身份幂等复用。
- Artifact DAG 边（快照→Edition→Render）与保留清理策略有测试覆盖。
- 新增 5 个 Phase 11 测试；全部质量门禁通过。

---

## Phase 12：EditionProfile + Prompt + Template Registry（已完成，2026-08-11）

### 目标

支持默认模板、显式模板、多内容风格和同一 Edition 多格式渲染；内容编排与视觉呈现完全分离。

### 前置决策门

- Phase 11 通过；
- 批准首批 Profile、默认选择规则和模板资产许可；
- 批准 Prompt 注册 Schema 与回归样本。

### 节点任务

1. 配置
   - 设计 `editorial/templates/edition_profiles/channels/prompts` 配置 Schema；
   - 所有配置含 `schema_version` 和跨文件引用校验；
   - 默认选择优先级：CLI→任务→Context→Club→全局。
2. Compose/Render 拆分
   - `compose` 只产生 EditionSpec；
   - `render` 只消费 EditionSpec，不访问 Story/Fact 补内容；
   - RenderArtifact 保存模板与 Renderer 版本、path、hash 和状态。
3. 首批 Profile
   - `daily-default`；
   - `transfer-radar`；
   - 至少两套文字/HTML 视觉模板。
4. Prompt Registry
   - 将硬编码中文润色 Prompt 迁入注册表；
   - 声明输入/输出 Schema、允许 Fact 状态、Provider 要求和降级策略；
   - 增加提示注入、事实越界和语言风格回归样本。
5. Manifest
   - 输出输入 Artifact、Profile、Prompt、模板、Renderer 和文件 hash；
   - 模板失败不得回滚 Edition 或事实数据。

### 验收条件

- 不指定模板时稳定使用默认模板；
- 同一 Edition 用两套模板渲染，Story/Fact/Source 引用完全一致；
- 更换写作 Prompt 生成新 Edition 版本，不无痕覆盖旧版本；
- 模板不能增加 EditionSpec 中不存在的事实；
- Markdown/HTML 安全、链接和快照测试通过。

### 验收结果（2026-08-11）

- 新增 `config/editorial.yaml`（Profile 与模板注册表）与 Prompt 注册表；交叉引用校验生效（未知模板/Prompt 直接报错）。
- `compose`/`render` 严格分离；`render` 只消费 EditionSpec 与模板主题，模板不携带事实。
- 首批 Profile：`daily-default`、`transfer-radar`；首批模板：`daily-clean`、`inter-navy`。
- 同一 Edition 两模板渲染：Story/Fact/Source 引用完全一致，仅视觉与品牌不同。
- 更换 Profile 版本生成新 Edition 版本，不覆盖旧版本；渲染清单 `manifest.json` 记录输入快照、模板、Renderer 与文件 hash。
- 官方来源判定改用 Source `authority` 角色；中文润色系统 Prompt 迁入注册表（`polish.zh.v1`）。
- `report` 兼容入口保留：旧 `daily_reports` 继续可读，同时产出默认 Edition 与模板渲染。
- 新增 6 个 Phase 12 测试；全部质量门禁通过。

---

## Phase 13：Editorial Context + ContentModule + Ranking（已完成，2026-08-11）

### 目标

根据实际赛事和新闻状态动态决定模块显示与排序，支持赛前、比赛日、赛后、转会窗口、国家队窗口和大赛等重叠情境。

### 前置决策门

- ADR-0013 评审；
- Phase 10 标注样本达到负责人批准的最低量；
- 批准球队范围、模块目录、强规则和初始权重。

### 节点任务

1. StoryClassification
   - 类别、球队范围、赛事、人物和主题分类；
   - 保存方法、规则/Prompt 版本、置信度和证据；
   - 支持人工纠正并回灌 fixture。
2. EditorialContext
   - 以赛历、距开球时间、Story 密度和人工覆盖生成可叠加 Context；
   - 大赛由赛事日历/征召触发，不硬编码年份；
   - 保存分项证据、权重、规则版本和覆盖失效时间。
3. Module Assignment
   - 实现 official/transfer/match/press/availability/national/training/academy/player-life/business/history/fact-check/next-up；
   - 空模块不输出；模块容量和必选规则配置化。
4. Ranking
   - Confidence、Content Priority、Transfer Probability 分离；
   - 先发布资格与 P0～P3/HOLD，再在层级内计算分项；
   - 实现新鲜度、Delta、球队范围、情境、紧迫度和多样性修正。
5. 人工编辑
   - 置顶、降权、隐藏、改模块形成 `review_actions`；
   - 统计人工调整率和原因。

### 验收条件

- 赛前/赛后/转会窗口 fixture 产生正确 Context 和模块；
- 官方转会、正式首发和赛果命中强规则；
- 低可信热门传闻不得进入事实型头条；
- 标注集上的模块准确率、排序满意度和审核耗时达到批准目标；
- 每个排序结果可展示分项、规则和 Context 证据。

### 验收结果（2026-08-11）

- 迁移 `0014` 新增 `story_classifications/editorial_contexts/rank_decisions/review_actions`。
- 新增 `config/classification.yaml`（13+ 类别、球队范围）、`config/contexts.yaml`（10 个可叠加 Context 与信号权重）、`config/ranking.yaml`（P0～P3/HOLD、八项分项权重、强规则、球队范围权重）。
- 新增 `club-news classify / context / rank / review` 命令；`compose` 在存在排序时按内容模块编排，头条守卫禁止低可信传闻进入事实型头条。
- 真实数据验收：78 个 Story 完成分类；当日 Context 自动命中 `transfer_window=0.8`、`matchday=0.6`、`post_match=0.5`；14 条 RankDecision；Edition 输出 `headline/transfer_radar/match_center/official_alert/availability/academy_watch/general_news/player_life` 内容模块且空模块不输出。
- 人工动作（hide/pin/change_module）可审计并可参与重排；每个 RankDecision 保存分项、权重、强规则命中与规则版本。
- 新增 4 个 Phase 13 测试；全部质量门禁通过（92 测试）。

---

## Phase 14：Transfer Intelligence Ledger（已完成，2026-08-11）

### 目标

以 TransferCase/Claim/Outcome 管理官宣前的消息演进，正确处理交易阶段、冲突和外部中止，并生成可解释概率区间。

### 前置决策门

- ADR-0014 评审；
- 确认首批转会 Claim 类型、Outcome 口径和人工核验责任人；
- 确认转会概率仅内部使用还是允许对外展示。

### 节点任务

1. TransferCase
   - 球员、方向、起止俱乐部、竞争方、当前阶段和状态；
   - 支持 rumor/contact/negotiation/bid/agreement/medical/signed/official 及 stalled/refuted/aborted；
   - 多日 Story 关联和时间线。
2. TransferClaim
   - 抽取具体 Claim、条件、时间范围、Publisher/Origin 和原文；
   - 转载 Claim 合并到 origin；
   - LLM 输出受 JSON Schema 约束。
3. ClaimOutcome
   - confirmed/partial/refuted/fabricated/aborted_external/changed/unknown/superseded；
   - 体检失败、注册问题、临时变更等不误罚来源；
   - Outcome 绑定证据和人工复核。
4. ProbabilitySnapshot
   - 按阶段基准、来源、独立 origin、证据质量、冲突和时效计算区间；
   - 保存 feature breakdown、模型版本和证据 cutoff；
   - 官宣转为 confirmed，不再输出概率。
5. Transfer Edition
   - 官宣置顶；一线队优先级高于预备队/青年队，具体权重配置化；
   - 时间线、较昨日变化、来源限定和冲突说明完整。

### 验收条件

- 四篇转载同一记者只形成一个独立 Claim；
- “已体检但体检失败”不降低正确 Claim 的可靠度事件；
- 概率变化能回放并解释；
- 官宣优先且覆盖普通传闻标题；
- 无法核验的 Claim 不自动计为错误。

### 验收结果（2026-08-11）

- 迁移 `0015` 新增 `transfer_cases/transfer_claims/transfer_claim_evidence/transfer_claim_outcomes/transfer_probability_snapshots`。
- 新增 `config/transfers.yaml`（Claim 关键词含意语、阶段映射、概率模型）与 `club-news transfer / transfer-outcome` 命令；`rank` 的 breakdown 增加转会 Case/阶段/Claim 数引用。
- 转载合并：四篇同一记者（Romano）的转载只形成一个独立 origin（测试覆盖）；`aborted_external`（体检失败等）不进入负面惩罚；`refuted` 会降低概率。
- 概率快照追加写并保存 feature breakdown、模型版本与证据截止；相同输入重算结果一致，状态变化后新快照保留旧记录可回放；官宣终态 level=official、区间 [1,1]、Case 关闭。
- 真实数据验收：当日 23 个转会类 Story 中抽取到 Diaby Case（阶段 bid、概率 45% [30%–60%]）；规则抽取英文优先、意语部分支持，LLM 辅助抽取留待迭代。
- 新增 5 个 Phase 14 测试；全部质量门禁通过（97 测试）。

---

## Phase 15：Source Discovery + Reliability Feedback（已完成，2026-08-11）

### 目标

自动发现但不自动启用信源；以长期 Claim Outcome 和来源健康数据生成带样本量/区间的内部可靠度快照。

### 前置决策门

- ADR-0015 评审；
- 确认 Web Search、社交平台和候选探测的许可与预算；
- 批准最小样本量、先验、时间窗口和人工申诉/修订流程。

### 节点任务

1. SourceCandidate
   - 从引用、外链、署名、账号、搜索和人工输入发现；
   - 域名/账号去重，记录发现证据和候选状态；
   - 候选过期、合并、拒绝和归档。
2. 合规与技术审批
   - 自动生成 Dossier 草稿，但 ToS/robots/版权结论需人工批准；
   - fixture、解析率、频率、失败策略和安全检查；
   - 只有 approved 后通过 Git 变更启用。
3. Source Health
   - 成功率、解析率、延迟、连续失败、结构变化和新鲜度；
   - 健康度影响抓取/降级，不直接等同内容可靠度。
4. Reliability Snapshot
   - Reporter/Organization × topic × claim_type × window；
   - 显示先验、有效样本、估计值、可信区间和漂移；
   - aborted_external/expired_unknown 等按 Phase 14 口径处理。
5. 校准
   - 概率 Brier Score、分桶校准和区间覆盖率；
   - 样本不足时只显示等级或“不足以评估”。

### 验收条件

- Discovery 无法直接创建 enabled Source；
- 未完成 Dossier 的候选不能进入生产采集；
- 内容可靠度与抓取健康度分开；
- 可靠度展示样本量和区间，不输出无依据的精确分；
- 所有信誉变化可追溯到 Claim Outcome。

### 验收结果（2026-08-11）

- 迁移 `0016` 新增 `source_candidates/source_candidate_evidence/source_health_snapshots/reliability_snapshots`；`config/reliability.yaml` 配置先验、窗口、最小样本与 Outcome 权重。
- `club-news discovery scan|list|add|approve`：自动扫描文章外链生成候选，候选仅 `discovered`；`approve` 无 Dossier 证据直接拒绝；没有任何代码路径创建 enabled 生产信源（测试覆盖）。
- `club-news health`：按 source_runs 生成成功率/延迟/连续失败/新鲜度快照；`club-news reliability`：按 (subject, topic, claim_type, window) Beta 更新，`aborted_external` 等中性 Outcome 不进样本，展示样本量/Wilson 区间/漂移，样本不足显示 insufficient。
- 真实数据验收：扫描到候选 `t.co`；两信源健康度 healthy（官方 33s、FCInterNews 114s）；可靠度因暂无 Claim Outcome 显示“暂无数据”。
- 新增 4 个 Phase 15 测试；全部质量门禁通过（107 测试）。

---

## Phase 16：Match Center + National Team + Social Evidence（已完成，2026-08-11）

### 目标

接入结构化赛程、阵容、比赛事件、国脚出场和合规社交素材，支撑比赛期和国家队窗口模块。

### 前置决策门

- 批准数据 Provider、API 权限、统计口径、成本与留存许可；
- 对每个 Provider/平台完成 Source Dossier 或等价档案；
- 批准球员/球队/赛事实体对齐方案。

### 节点任务

1. Evidence 类型扩展
   - article/social/official/fixture/lineup/appearance/transcript/media；
   - 统一 URL/外部 ID、事件时间、采集时间、hash、许可和解析版本。
2. Fixture/Lineup
   - 赛事、轮次、对手、开球时间、状态、比分、阵容和比赛事件；
   - 延期、取消、加时、点球和赛程修订。
3. Match Content
   - 历史交锋、对手背景、赛前意图、首发、结果、采访和球员表现；
   - 历史/统计不得由 LLM 记忆生成。
4. National Team
   - 征召、退队、出场、分钟、进球、伤病和回归；
   - 大赛与普通比赛的 Context 权重。
5. Social
   - 官方 API/公开嵌入优先；账号身份、原帖 URL、删除/更新和媒体许可；
   - 隐私、私人账号和版权边界。

### 验收条件

- 赛前、首发、赛果和赛后 fixture 全链路通过；
- 赛程修订不会生成重复比赛；
- 历史交锋和球员表现可追溯至 Provider 记录；
- 国脚模块只包含有效俱乐部成员；
- 未授权社交媒体素材不会进入对外 Artifact。

### 验收结果（2026-08-11）

- 迁移 `0017` 新增 `fixtures/lineups/player_appearances/squad_memberships/national_team_callups`；`config/match.yaml` 配置开球前后 Context 窗口与权重。
- `club-news match add-fixture|add-lineup|add-callup|add-squad|list` 幂等写入；同一对阵+开球时间修订只更新不重复（赛程修订不产生重复比赛）。
- Context 由赛程驱动：开球前 6 小时触发 `pre_match=0.7`、进行中 `matchday=0.9`、完赛 `post_match=0.8`；有效国脚征召触发 `international_break=0.6`。
- 国脚模块成员过滤：只有 `squad_memberships` 内有效球员可进入国家队模块（测试覆盖）。
- 阵容/出场记录带 `source_url` 可追溯；社交媒体素材默认不允许进入对外 Artifact（沿用抓取合规边界）。
- 真实数据验收：录入 Inter vs Bologna 赛程与 Lautaro 征召后，当日 Context 自动出现 `pre_match=0.70` 与 `international_break=0.60`。
- 新增 4 个 Phase 16 测试；全部质量门禁通过（111 测试）。

---

## Phase 17：Channels + Audio/Video + Limited Publishing（规划）

### 目标

在同一 EditionSpec 上生成公众号、音频和视频 Artifact，并建立审核、草稿发布、失败重试和更正审计。

### 前置决策门

- Phase 12 的模板契约稳定；Phase 13 的内容排序通过人工验证；
- 确认公众号账号/API 权限、外链、原创、图片和发布规范；
- 确认 TTS、音乐、图片/视频素材授权与预算；
- 批准审核责任人、发布时段、更正与撤回流程。

### 节点任务

1. 公众号
   - 可粘贴 HTML/正文、封面、摘要、标签和发布检查单；（草稿箱切片已实现：模板渲染 Edition → `club-news wechat push` 进草稿箱）
   - 再接草稿箱，不直接自动发布；（已实现：只进草稿箱）
   - 素材上传、外部 ID、失败重试和发布审计。（素材上传/外部 media_id/发布审计已随 `publication_records` 落地；人工正式图文发布已有代码，状态/恢复已修，真实正式发布未验收；定时发布、订阅者消息群发与撤回仍规划，ADR-0020）
2. Audio
   - ScriptSpec、发音词典、TTS、时长和响度检查；
   - Provider/声音/参数/成本/审核记录。
3. Video
   - Storyboard、授权素材、卡片动画、配音、字幕和 ffmpeg 合成；
   - 首先只做约 1 分钟样片并人工审核。
4. Review/Publish
   - `review_actions`、`publication_records`；（`publication_records` 已随草稿箱落地，迁移 0020）
   - required Source、事实、来源、素材许可和格式检查；
   - Publication 失败不回滚 Edition/Fact。
5. 可观测与更正
   - 渲染/上传/发布成功率、人工退回率和成本；
   - 更正、撤回和重新发布保留版本链。

### 验收条件

- 同一 Edition 的文稿、音频和视频核心 Fact/Source 一致；
- 未审核或素材许可不完整时不能发布；
- 草稿箱失败可重试且不重复创建；
- 音视频 QC 和人工审核记录完整；
- 自动发布仍需单独 ADR 和连续审核数据批准。

---

## V2+：多俱乐部与规模化（规划）

- 全局 Article/Evidence + `article_club` 关联，解决跨俱乐部同文；
- 俱乐部隔离的 Profile、编辑政策、品牌模板和权限；
- Story/Fact/TransferCase 搜索、历史演进和轻量审阅界面；
- PostgreSQL、对象存储、队列和分布式 Worker 仅在容量证据支持时引入；
- 多用户审批、审计、数据保留和灾难恢复；
- 多语言与更多渠道。

## GitHub 里程碑建议

1. `M0 - Bootstrap`
2. `M1 - Collect reliably`
3. `M2 - Understand provenance and stories`
4. `M3 - Fact-safe reporting`
5. `M4 - Operable daily draft`
6. `M5 - MVP validation`（当前）
7. `M6 - Replayable editions`（Phase 11/12）
8. `M7 - Contextual editorial`（Phase 13）
9. `M8 - Transfer intelligence`（Phase 14/15）
10. `M9 - Match and national-team data`（Phase 16）
11. `M10 - Multi-channel publishing`（Phase 17）

每个里程碑拆 Issue 时，至少包含：背景、范围/非范围、输入输出契约、配置变更、迁移、测试样本、验收命令、观测指标、安全/合规检查、兼容性和回滚方式。详细功能与建议表结构见 `docs/design/modular-editorial-platform.md`。
