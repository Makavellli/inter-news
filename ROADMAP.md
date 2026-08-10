# 阶段性迭代计划

路线采用“一个阶段一个可验证增量”。每阶段必须完成测试、文档、迁移/兼容说明和验收，未经确认不得自动进入下一阶段。

## 总览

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
| V1+ | 产品化 | 多俱乐部、Web、自动发布、扩容 | 由实际用户与容量数据驱动 |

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

---

## V1：有限产品化

按验证结果选择，不默认全部实施：

- 发布适配器（先草稿箱，再自动发布）；
- Web Search discovery 与域名信誉表；
- 新增 3～5 个经验证来源；
- 轻量审阅界面、人工纠正与评测面板；
- Story/Fact 搜索与历史演进；
- OpenAI API Provider、预算与用量控制。

## V2：多俱乐部与规模化

- 全局 Article + `article_club` 关联，解决跨俱乐部同文；
- 俱乐部配置模板、隔离的编辑政策和品牌模板；
- PostgreSQL/对象存储/队列仅在容量证据支持时引入；
- 权限、审计、多用户审批、数据保留策略；
- 多语言与按渠道生成。

## 建议的 GitHub 里程碑

1. `M0 - Bootstrap`
2. `M1 - Collect reliably`
3. `M2 - Understand provenance and stories`
4. `M3 - Fact-safe reporting`
5. `M4 - Operable daily draft`
6. `M5 - MVP validation`

每个里程碑拆 Issue 时，至少包含：背景、范围/非范围、契约变更、迁移、测试样本、验收命令、观测指标、安全/合规检查和回滚方式。
