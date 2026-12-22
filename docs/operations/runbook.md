# 每日运行手册（Shadow Run）

处理链路、已确认编辑口径与执行边界的主说明见[采编到公众号草稿指南](../onboarding/09-system-operation-and-adjustment-guide.md)。本手册维护实际命令、失败处理和复核SOP。

日常业务从运行目录的 `main` 启动；功能开发使用隔离 worktree，验证后合回 main。切换版本时重新构建前端、重启原服务，并记录 Git 提交号。分支职责、旧分支和具体命令见[分支管理说明](branch-workflow.md)。

启动快捷方式指向项目根目录的 `start-webui.cmd`。首次安装或依赖改变时，准备前端可能需要数分钟；可执行 `./start-webui.cmd -PrepareOnly -NoOpen` 单独检查依赖和构建。已有健康服务时重复启动会打开现有页面；不健康或其他服务占用端口仍会报错。新代码需要重新构建和重启，不能把快捷方式复用现有页面当作已加载新代码。

## 事件重复与评论署名（2026-11-05）

2026-12-16 归并润色结构失败恢复：report 阶段若出现 ClubRelevance 的未知 relation 或缺少 reason，检查合写任务是否传入 club_scope_policy。修复后沿用原输入从 report 续跑，不能把未知值映射为准入或手补理由。重试现在提供前次校验反馈；主体依据和索引仍须完整校验，不在范围内的合写稿停止冻结。原失败报告与数据库备份保存到 outputs/verification/<日期>/morning-pipeline/。

2026-12-14 选稿集合失败恢复。当 collect、edit 成功而 report 报“事件选稿必须完整覆盖本期ID”时，先保存原 execution-report.json、progress.json 并用 SQLite backup API 备份运行库。核对当天尚无已推 Edition、配置哈希未变和原运行保有 input_news_item_ids、source_health、since 后，可运行 `uv run club-news run --club inter --date YYYY-MM-DD --resume-from report`，继承原采集集合和时间窗，继续选稿、审稿及草稿投递。无需重新采集或翻译。新重试反馈列出缺失、重复及虚构 ID，仍失败则保留失败状态。投递后用 wechat get 回读精确 media_id，核对标题、简介、正文及图片。恢复完成前保留旧失败历史，不执行正式发布。

新稿默认启用`editorial.coverage`。run/report/compose应用入口在原始快照后执行语义选稿；显式旧快照或input-run重放保留原稿。已推同场战报的纯回顾排除，重要人物采访可单列，同一采访多家转述合并，独立评论/伤情/处罚/提名仍保留。

检查新快照`coverage.plan/history/dispositions/candidates`和Edition目录`selection.json`。previously_covered须有历史Edition/Story引用，merged_into_event有代表Story；HOLD/隐藏稿不参与归并。模型计划失败、候选编辑未完成、缺原文或归并材料超过30000字符时停止新稿生成。Mock不提供语义选稿，离线测试须注入计划或关闭策略。

署名查看NewsItem.author、data.authors/article_section及快照source_credits。评论首段须明确平台、作者、已知身份与篇名，未知身份不补造。Prompt不等同语义验收；多人采访合集、同场不同采访和新提名需重点抽查。

Python变更后重启Web服务加载新契约。本次9条复核版`9f50d1be-7098-4143-a4cc-40327a88534a`已按用户授权从隔离库登记到生产库并上传，回读与复推通过；同类隔离库稿件须先登记最小依赖，不能直接向生产库push未登记的ID。原稿保留；见[ADR-0025](../adr/0025-event-coverage-and-byline.md)。

## 目标

通过 7～14 天影子运行验证采集、去重、Story、Fact、评分与日报质量，达标后进入 MVP 1.0。

## 每日流程

2026-10-30起，每次运行检查report节点stats的`collected_count/candidate_count/selected_count/untranslated_count`及`coverage_path`；`content-coverage-<run-id>.json`逐原文列出Story、评分和入选/落选原因，Edition旁`selection.json`记录栏目禁用、容量、层级等原因。综合版默认不限合格候选；专题版仍按配置筛选，篇数不同必须能由审计解释。真实编辑后端存在未完成的入选稿时自动草稿记`editing_incomplete`并降级。

续跑只继承同club/date最近一次运行的输入、原健康度与Edition；配置变化或旧记录没有绑定时失败，请完整运行或用固定快照生成独立版本，不能靠续跑绕过采集失败。旧草稿和Edition不原地修改。规则与配置边界见[ADR-0021](../adr/0021-content-selection-consistency.md)。

排序不满意时使用内容工作台：查看当日贡献和强规则 → 记录人工动作 → 等队列成功后重算 → 固定原输入生成独立调整版 → 预览/推送新 Edition。旧草稿不会自动更新。CLI 的 review/rank/compose 保留；reset 可恢复自动并保留人工历史。完整步骤见 [Web 说明](../web-console.md)，中期分组采集和中文编辑计划见 [产品计划](../design/editorial-workbench-product-plan.md)。

可选控制台入口：确认 Node.js 20.19+，先在 `web/` 执行 `npm install && npm run build`，再在仓库根目录执行 `uv run club-news web`。浏览器默认打开 `http://127.0.0.1:8765`。控制台用于查看和触发现有能力，不替代本手册中的 SourceRun 人工核查和 Phase 10 质量门槛。

1. 采集与全流水线：`uv run club-news run --club inter --date $(Get-Date -Format yyyy-MM-dd) [--since-hours N]`（14 节点：collect→…→score→classify→context→rank→edit→report→cards→wechat；`wechat` 末节点在 `config/wechat.yaml` 的 `auto_push: true` 且已配置密钥时自动推送草稿，否则记为 SKIPPED 并记录原因（Job 不因此失败）；`--since-hours` 决定采集与日报时间窗，默认 `app.job.lookback_hours`）。中文编辑失败的单篇会标记 `edit_status=error` 并计入运行日志，不中断整条流水线；完整run的编辑/日报/快照只使用本次实际抓取集合（含幂等命中），不因首次采集时间邻近而混入前次文章；栏目内按原文发布时间倒序。
2. 检查执行报告：`outputs/<date>/<club>/execution-report.json`，确认所有 stage 为 ok；还必须检查该 Job 的 `source_runs` 或采集日志，all-failed 已终止并记 `FAILED`，partial 已记 `PARTIAL_SUCCESS`，成功采集的稿件继续审稿和自动推草稿；required Source仍未建模（续跑健康度已绑定），不能只看 stage=ok。
3. 人工审核 `daily-news.md`，填写 `docs/templates/daily-evaluation.md` 或生成 Gold Set JSON。
4. 录入评测：`uv run club-news evaluate --club inter --date <date> --gold <gold.json>`
5. 查看指标：`uv run club-news quality --club inter`
6. 发现问题时回灌 fixture，并更新对应规则版本。
7. 中文润色校验：`run` 已自动执行 `edit`；如需重做运行 `uv run club-news edit --club inter`。后端在 `config/ai.yaml` 选择（mock/codex/openai_compat），系统 Prompt 注册在 `config/prompts.yaml`，密钥放环境变量或本地 `.env`。
8. 生成可发布 Edition：`uv run club-news compose --club inter --date <date> --profile daily-default`，再用 `uv run club-news render <edition-id> --format html --template inter-navy` 渲染指定模板；`uv run club-news snapshots --club inter --date <date>` 可查看可重放的输入快照。
9. 历史重放：`compose --as-of <ISO时间>` 只读取该时点前的决策；`--input-run <run>` 复用指定运行的最后快照，防止未来新闻污染历史 Edition。
10. 情境排序：`uv run club-news rank --club inter --date <date>` 会依次执行分类→Context→排序；`club-news context --override transfer_window --weight 0.9 --operator <你> --reason <原因>` 可人工覆盖；`club-news review --story <id> --action pin|demote|hide|change-module --operator <你>` 记录人工编辑并参与重排。
11. 转会情报：`uv run club-news transfer --club inter --date <date> --list` 抽取转会 Claim 并生成概率快照；`club-news transfer-outcome --claim <id> --outcome aborted_external --operator <你> --reason <原因>` 记录核验结果（体检失败等外因中止不会处罚来源）。
12. 信源与健康：`uv run club-news discovery scan --club inter` 扫描候选、`discovery approve --candidate <id> --operator <你> --dossier <结论>` 审批（必须 Dossier，批准后仍需 Git 改 sources.yaml 才启用）；`uv run club-news health --club inter` 或控制台「生成健康快照」按指定窗口生成抓取健康度，控制台信源卡片「测试」可单次真实抓取不落库；健康检测目前为手动触发，`daily_run_at` 尚未接入定时器。
13. 可靠度：`uv run club-news reliability --club inter` 生成/查看 Reporter/Organization 可靠度（样本/区间/漂移）；需先积累转会 Claim Outcome。
14. 比赛数据：`uv run club-news match add-fixture --competition "Serie A" --home Inter --away Bologna --kickoff <ISO>` 录入赛程；`match add-callup --player ... --team ... --from <date>` 录入征召；`match list` 查看；`context` 会自动读取赛程/征召生成 pre_match/matchday/post_match/international_break。
15. 自我进化（A/B 权重）：`uv run club-news experiment run --club inter --date <date> --override "ranking.weights.base_importance=0.30,..."` 自动产出 base/variant 两份 Edition 和 `outputs/<date>/<club>/experiments/<id>/comparison.md` 对比报告（`experiment report` 可重新生成）；人工对比后 `experiment decide --experiment <id> --winner base|variant --operator <你> [--write-back]`，写回时原 ranking.yaml 自动备份为 `.bak-<id>`，需 review 后提交。
16. 编辑策略校准：`uv run club-news calibrate collect --club inter [--date <date>]` 把人工纠偏与待观察名宿/媒体言论写入 `outputs/<date>/<club>/calibration/signals.json`；`calibrate propose [--signals <json>]` 让 LLM 生成经确定性校验的调整提案（`proposal.json`，**不自动应用**），review 后手工改 YAML，或把建议值转成 `experiment run --override` 做 A/B 再裁决写回。

为 Phase 17 提供校准证据时，人工模板还应记录当天 Context、期望模块、球队范围、排序调整及转会 Claim 后续结果；Phase 13 起 Context/Rank/Review、Phase 14 起 TransferCase/Claim/Outcome、Phase 15 起 ReliabilitySnapshot 已自动入库，可直接用于排序满意度与可靠度标注。

## 公众号草稿箱（自动推送 / 人工搬运）

### 联调前置检查（2026-10-03）

T1/T2 已修复并通过离线回归；本地凭据与草稿箱查询已验证，真实采集/中文编辑在隔离数据库中跑通。继续按 [项目进展](../project-status.md) 核验真实草稿与手机预览。2026-10-04 用户确认启用 `auto_push: true`，仅自动上传草稿，`publish_mode: draft` 保持正式发布关闭。T3中的续跑健康度与确切Edition绑定已于2026-10-30修复，required Source仍待完成，影子运行继续核查 SourceRun。

草稿联调只需预览、手工推送、查询与手机复核、验证复推和测试草稿删除；保持 `publish_mode: draft`。正式发布能力已有代码，实际发布另行人工触发。

### 自动推送（需要 AppID/AppSecret）

2026-11-29：模型 API 的 `auto_edit` 模式执行审核→按冻结原文修订→整期复审→上传草稿，覆盖新闻标题、正文、分享标题和摘要；三轮整期迭代后，已独立确认的末轮修订直接收口；仅无可执行修正的严重问题记处理失败。常见队名、译名和信源归属错误由模型直接纠正，无逐项人工确认。公众号推送记录可展开查看已应用修改，Edition 下保留历轮审核。最终回执记录 `applied_edits/review_artifact_ids/reviewed_spec_path`，原 Edition 不覆盖。模型失败、证据不足以修复严重问题或循环修订仍会记录处理失败，重试继续走相同审核入口。


- 前置条件：把 `WECHAT_APP_ID` / `WECHAT_APP_SECRET` 写入本地 `.env`（不提交）；在微信公众平台「设置与开发 → 基本配置」重置/生成 AppSecret，并把出口公网 IP 加入白名单。API 草稿接口只对已认证的订阅号/服务号开放，个人主体或未认证账号会被回收权限，此时改用下方人工搬运。
- `run` 流水线在 `cards` 之后执行 `wechat` 末节点：`auto_push: true` 时自动把本次运行绑定的确切Edition推送为公众号草稿并写 `publication_records`；`auto_push: false` 或未配置密钥时记为 SKIPPED 并记录原因（Job 不因此失败）。部分信源失败时，Job 记 `PARTIAL_SUCCESS` 并保留失败原因，成功采集的稿件继续审核和上传。全部信源失败时流水线在 `collect` 后终止并记 `FAILED`。
- 手动命令：
  - `uv run club-news wechat preview <edition-id>`：只渲染本地 HTML，不请求微信；
  - `uv run club-news wechat push <edition-id> [--issue-no N] [--cover-image-url URL]`：上传封面与正文图片并新增草稿，返回 `media_id`；
  - `uv run club-news wechat list|get|delete <media_id>`：查询/查看/删除草稿箱。
- 正式发布（人工触发，ADR-0020）：把 `config/wechat.yaml` 的 `publish_mode` 改为 `manual` 后，执行 `uv run club-news wechat publish <edition-id>`（或在控制台「公众号草稿」页点「正式发布」）提交草稿正式发布并轮询到终态；命令会拒绝未推草稿/已发布的 Edition。状态按微信官方契约处理：0 成功、1 发布中、2/3/4 失败、5 用户删除、6 系统封禁；仅 0 记为 published。轮询超时/查询出错保留 `publishing` 与 `publish_id`，再次执行沿原 ID 查询，不重新 submit。提交响应丢失则为 `publish_unknown`，必须人工核对远端结果。发布前完成预览复核。此处调用发布接口，不代表向订阅者群发消息。默认 `publish_mode: draft` 时命令直接拒绝执行。
- 同 Edition/同内容/同账号再次 push 返回原 media_id；修改发布选项会拒绝复推，先核对并删除旧草稿或生成新 Edition。`push_uncertain` 必须通过草稿箱核对，不能直接重试；经人工确认不存在远端草稿后才可修复本地记录为 failed（尚无自动对账命令）。`wechat delete` 成功后本地状态改为 deleted。
- 产物：`outputs/<date>/<club>/wechat/<edition-id>.html`；推送状态可在管理控制台「公众号草稿」页查看。
- 时间窗与排序：`run`/`compose` 用 `--since-hours` 限定采集时间窗，Edition 与公众号草稿只纳入窗口内 Story（默认 `app.job.lookback_hours`）；比赛日时比赛结果优先作头条，比赛中心/发布会/采访模块排在转会等之前，比赛类条目按“结果→事件→球员反应→发布会→名宿言论”叙事顺序排列。
- 当前模板：`wechat/meazza_post_wechat_template_refine_v4.html`；v2_demo 是视觉基准，v2/v3 保留。米色外层与白色新闻区均写入正文，6px 侧边 + 16px 内边距维持参考的 22px 阅读起点；主题/标题/来源左对齐，来源 span 保留蓝色。序号/主题为紧邻行内元素、间距 10px；过渡/分隔为背景 PNG 细线 + 128px/46px 中心遮罩，末条无星号分隔，无表格/calc。复制模板须同时复制 assets，src/style url() 中被引用的装饰上传失败会停止建稿。IP 已加白，最新「截图对照复核」草稿回读/复推通过；行内布局、背景线/遮罩、斜纹高度和手机字体/间距仍需预览确认。详见 [样式对比](../wechat-style-comparison.md)。
- 测试标识放 `draft_title_prefix`，仅进入草稿外部标题；不要在 issue_title 或 issue_no 填长测试字样改变内文头部。标题/正文两档字号配置在 wechat.typography。
- 人工复核：重点核对上述装饰、手机图片与正文间距、模块顺序、头条是否为比赛结果、是否有同一新闻在头条与正文模块重复。API 回读保留样式不等于手机视觉验收通过。

### 人工搬运（无 AppSecret 时的备用流程）

任何能登录微信公众平台后台的账号都能手动建草稿，不依赖 API 权限：

1. 生成预览 HTML（无需密钥）：`uv run club-news wechat preview <edition-id>`，或在控制台「公众号草稿」页点「预览」；产物在 `outputs/<date>/<club>/wechat/<edition-id>.html`。
2. 用 Edge/Chrome 打开预览，先人工通读标题、摘要、各栏目、正文与文末来源链接。
3. 登录 mp.weixin.qq.com → 内容与互动 → 草稿箱 → 新的创作 → 图文消息。
4. 填头部：标题、作者、摘要、原文链接（如配置了 `content_source_url`）。
5. 正文搬运：预览页 `Ctrl+A` 全选 → `Ctrl+C` → 编辑器 `Ctrl+V`，内联样式版式基本保留。
6. 图片单独处理：预览中图片是信源站远程 URL，微信不会自动拉取。逐张在预览页右键「复制图片」→ 编辑器对应位置 `Ctrl+V`（微信自动转存到 `mmbiz.qpic.cn`），或先下载到本地再用编辑器「图片」上传。
7. 封面：编辑器右侧「封面和摘要」→ 从正文/图片库选择第一条新闻配图，按 2.35:1 裁切。
8. 「保存为草稿」后在草稿箱复核：文末来源链接齐全、无裂图、标题/作者/摘要正确，并用手机预览扫码确认。

### 中文稿逐篇复核

2026-12-19 起，选稿快照的 coverage.editorial_actions 保存重复段落，版本目录 selection.json 的 editorial_actions 还记录重复图片、来源和保留稿件。公众号回执 payload.skipped_duplicate_photos 记录跳过的单图，审核报告 issues、resolved_issues 及回执 applied_edits 用于复查修订。排查时按 Edition 查对应版本，结合原文确认后把可复现问题加入回归用例。见 [整期去重与审稿纠错记录](../adr/0029-editorial-recurrence.md)。

当前 `polish.zh.v1` 注册版本为 9。比赛与直播时间默认只写北京时间，核对标题与正文的日期、星期和钟点。确有必要时才补充当地时间，并用中文标注。赛前审校需从官方当地开球时间按比赛地时区换算，例如 2026 年 11 月 8 日意大利当地 18:00 对应北京时间 11 月 9 日（周一）01:00。Prompt 规则仍需人工核验。

2026-10-27 起，`polish.zh.v1` 注册版本为 `2`。编辑环节传入完整原文，不再每篇截取3,000字符；合计原始材料超过30,000字符时该篇报错，需先分篇处理，不会只翻译前半篇。OpenAI 兼容后端拒绝非正常终止的输出，真实后端均检查标题和正文为非空字符串。微信正文保留单换行与空行，避免赛程、采访被粘成一段；原稿完全没有换行时，需要编辑分段，渲染器不会凭空判断语义。

推送前逐条检查：标题承诺的内容是否全部覆盖；导语是否交代事实与结果；采访是否分清说话人；长文是否有完整结尾；名字和足球术语是否统一；比赛时间是否使用事件本身的日期/时区，是否跨日。对原文内部矛盾保留待核实记录，不猜测统一分钟或名单。AI 的 notes 目前不由编辑环节持久化，不能只凭状态 translated 判断人工验收完成。

人工修订应保存原 Edition/草稿，使用新快照和独立 profile_version 生成优化版，核对15条等具体篇数、来源与顺序后推送，再通过微信 get/list 回读段落和实际内容。不要通过覆盖旧快照来“修复”历史；也不要为补正文重跑全量采集。运行中的 WebUI 需重启以加载 Python 代码修改。

## 影子运行门槛（连续 7 天达标）

- 重大新闻召回率 >= 90%
- 严重事实错误 = 0
- 无来源事实 = 0
- 重复 Story < 5%
- Daily Job 成功率 >= 95%

## 运维要点

- 机器需保持开机、桌面 App 运行（Scheduled tasks 模式）或配置系统任务计划。
- 备份：`data/club_news.db`、`outputs/`、`config/` 与 `uv.lock`。
- 恢复：先回滚代码/配置，再恢复数据库，最后重跑 `run`。
- 排障：先看 `execution-report.json` 的 stage error，再按 `docs/onboarding/07-debugging-faq.md` 定位。

## 环境变量

| 变量 | 默认 | 说明 |
| --- | --- | --- |
| `CLUB_NEWS_ENV` | `development` | 运行环境标签 |
| `CLUB_NEWS_CONFIG_DIR` | `config` | 配置目录 |
| `CLUB_NEWS_DATA_DIR` | `app.yaml paths.data` | 数据目录 |
| `CLUB_NEWS_OUTPUT_DIR` | `app.yaml paths.outputs` | 输出目录 |
| `CLUB_NEWS_DATABASE_URL` | `sqlite:///data/club_news.db` | SQLite 连接串 |
| `WECHAT_APP_ID` | 无 | 微信公众号 AppID（草稿箱对接） |
| `WECHAT_APP_SECRET` | 无 | 微信公众号 AppSecret（草稿箱对接） |

密钥只从环境变量读取；`.env` 不提交，样例见 `.env.example`。
## 已知限制

- 控制台当前只支持回环单用户模式；请求头角色用于本地审计，不是真实远程认证，不得改成公网监听。
- 配置中心的「模型 API」可保存连接、任务分配和审稿模式，其他配置为脱敏只读视图。`web/dist` 为本地构建产物，不提交 Git。

- Inter 列表仅抓取单页，补漏依赖高频运行；Phase 10 观察期验证召回。
- FCInterNews 全文保留为个人研究用途；商业化需联系编辑部。
- Football Italia 已按用户明确指令启用国米 RSS，Feed 内正文、署名与原文链接进入原流水线，首张有效图片作封面候选；只读最新一页，影子运行需观察 Feed 覆盖率与正文完整性。用户的非商用、注明来源说明与站方许可状态分别记录在 [Dossier](../dossiers/football_italia.md)，未将其视为站方书面授权。
- `CodexProvider` 尚未在 CI 启用，事实抽取默认使用规则 + MockProvider。
- Phase 11/12/13/14/15/16 已可用：EditionSpec、输入快照重放、多 Profile/多模板渲染、Story 分类 + Context + 排序 + 人工 review、转会 Claim 账本与概率快照、信源候选发现与 Dossier 审批、健康度与可靠度快照、比赛/国脚数据、A/B 权重实验（自我进化）。
- Phase 13 排序权重、Phase 14 概率模型与 Phase 15 可靠度均为待校准初值，需影子运行标注集/Outcome 积累；Phase 16 赛程/征召数据当前靠确定性录入，尚未接第三方 Provider；公众号草稿箱（新增/查询/删除草稿）与人工触发的正式发布（`wechat publish`，ADR-0020）已实现；定时群发、撤回与多频道发布适配器仍为 Phase 17 规划。
- 输入快照按内容 hash 幂等复用；同一身份且内容一致的重新 compose 直接复用原 Edition，不覆盖旧版本。被 Edition/Render 引用的 Artifact 受保留策略保护。
- `run --dry-run` 回滚数据库，预演产物写入 `outputs/dry-run/<run-id>/`，整个微信阶段跳过；采集 HTTP 与编辑 LLM 仍会调用。纯本地公众号预览使用 `wechat preview`。
- required/optional Source 与权威源失败后的 `DEGRADED` 发布闸门尚未完整实现；Phase 10 人工审核期间需检查 SourceRun。
- `report` 阶段当前会渲染卡片，完整 `run` 随后还会执行 `cards` 阶段；结果应幂等，但存在重复工作。

### 流水线成功但没有公众号草稿

先检查微信节点的状态及 `stats`：`auto_push_disabled` 表示自动推送关闭，`wechat_disabled` 表示接入关闭，`missing_credentials` 表示 WebUI 进程未读到密钥，`dry_run` 表示预演，`source_collection_failed` 为历史版本因采集失败跳过的记录。部分信源失败从本版起继续上传成功采集的内容，采集阶段保留降级状态。其余上述跳过原因均记 `SKIPPED`。成功上传时统计包含 `edition_id/draft_media_id`；无回执的旧成功记录显示“待核对”，不能据此认定上传成功。执行报告的 `wechat_skipped` 由实际阶段结果计算。

配置在新操作执行时重新加载；更新 Python 状态逻辑后应重启 WebUI，前端重建后刷新页面。补推使用本次确切 Edition 的 `wechat push <edition-id>`，无需重跑采集与翻译；补推记录在公众号草稿页，原流水线历史不改写为已上传。

### 调整公众号文章标题与卡片简介

品牌由 `wechat.issue_title` 控制。`card.include_date: false` 默认把外部标题位置让给新闻，改 true 可保留业务日期；正文模板头部的日期和刊号不受影响。`title_max_items` 默认 2，`digest_max_items` 默认 3；项目长度上限默认标题 64 字符、简介 120 字符，测试前缀计入标题预算。`item_max_chars` 控制单条要点的长度。`defaults.digest` 仅无新闻标题时回退，正常稿件不再使用固定口号。

已推草稿的标题/简介变化会被内容指纹检测到，直接复推同一 Edition 会拒绝覆盖；保留旧稿时应生成新的 Edition 版本。本次固定原候选快照，以 profile_version=card-v1 生成新版，上传前核对全部模块与原版完全一致。Python 改动后重启 WebUI 加载逻辑；后续流水线自动使用新规则。卡片实际折行/分享显示仍需手机预览。

### 审稿接口切换

2026-12-22 起按 [ADR-0032](../adr/0032-draft-first.md) 执行。控制台的模型设置中先选择主审和第一备用，再依次添加后续备用。建议先用一条历史稿验证原文引文、中文改写、整批 JSON、耗时与失败切换。连接测试只验证短请求。未获准使用的新服务不要分配真实稿件。

`config/ai-models.yaml` 中 `review_fallback_connection` 保留第一备用，`review_additional_fallbacks` 是后续最多三个已注册连接名。推荐试用顺序为 DeepSeek、百炼 qwen-plus、智谱 glm-5.3-flashx、Gemini。百炼使用控制台对应工作空间的兼容地址和独立的 DASHSCOPE_API_KEY，智谱使用开放平台兼容地址和 ZHIPU_API_KEY。只将变量名填入控制台。新增密钥后重启服务。参考[百炼结构化输出](https://help.aliyun.com/zh/model-studio/qwen-structured-output)及[智谱模型说明](https://docs.bigmodel.cn/cn/guide/models/vlm/glm-5.3-flash)。

草稿列表显示「待复核」时，查看审核原因、遗漏图片和修订历史。已送达只表示微信回读成功。需修正的稿件请核实原文后生成新的已审版本，重复推送同一版本会复用原回执。微信后台不会自动阻止人工发布，请勿直接发布带警示的稿件。

若审核问题中出现 `repair_rejected=repeated_context`，该替换会重复片段外的文字，系统已保留原句。按原问题严重程度处理，重大问题仍须修正，普通提示无需因此重跑整期。

在审核记录中核对 model_attempts、batch_models、checked_count 和 blocking_count。技术失败按主审、备用、可重试主审的顺序续接，同次调用保留已复核批次。检查数含分享卡片。模型连接测试只能验证小请求，遇到引文错误先查看稿件编号和依据字段，严禁跳过内容阻断。详见 [ADR-0030](../adr/0030-review-batch-recovery.md)。

### 封面上传失败与 IP 白名单

如果公众号草稿页没有记录，先确认右上角业务日期，再刷新浏览器加载最新构建。2026-10-10 曾存在前端遗漏 publications/editions 请求的缺陷，已修复；失败记录也会列出，并可按同一 Edition 点击推送。仅前端修复不要求重启 Python 服务，`npm run build` 后刷新页面即可。

封面上传的微信 API 错误（例如 40164 白名单、40001 凭据、48001 权限）直接传播到 CLI/Web 节点及失败审计，不再替换为“没有可用的封面图片”。该通用提示仅表示没有候选或图片下载/其他封面处理失败。网络出口变化时需在公众号后台新增错误中给出的 IPv4，并保留旧地址；白名单生效后按确切 Edition 重推，无需重新采集和翻译，也不建议 resume-from wechat（原健康度/Edition 绑定仍有缺口）。

本次 2026-10-08 的补推命令：`uv run club-news wechat push 7d5d68ce-53c2-4c39-9189-c39698d492e0`。该命令只上传草稿，正式发布仍受 draft 闸门阻止。

## 主体范围或正文配图异常（2026-10-31）

同链接出现旧正文时（2026-11-01 修复）：检查 `NewsItem.data.source_external_id/supersedes_news_item_id/revision_number`、SourceRun 实际输入 ID 和快照 `latest_body`。新正文应另存修订、进入本次集合；仅列表日期刷新不应放行旧正文，覆盖审计记 `outside_publication_window`。官网详情日期也会复核。媒体自己的订阅/频道推广按 Prompt v5 排除。已推内容使用新快照/新 Edition 修订，原草稿保留；不要覆盖旧 NewsItem 或原输入快照。见 [ADR-0023](../adr/0023-source-content-revisions.md)。

1. 默认启用 `editorial.primary_subject_only`; 先查Story的 `data.club_relevance`: `in_scope`、`relation`、`reason`、`source_urls`。仅提到意甲或德比不代表准入; 外租表现须原文明示本俱乐部关系。
2. `content-coverage-<run-id>.json`区分正常 `out_of_scope` 与审核未完成 `scope_unreviewed`。后者阻止自动推送, 记 `scope_review_incomplete`, 应检查AI错误并完成审核, 不要通过关闭范围开关绕过。
3. 图集查看 `NewsItem.data.body_media`、输入快照和Edition模块 `render_hints.body_media`。官网当前提取正文Text/SingleImage组件, 不抓相关推荐。源码有图而快照无图时先修采集/冻结, 不靠模板猜图。
4. 图集任一下载或上传失败均停止建稿并保存失败记录; `failed`且没有远端ID时可按同一Edition重试。`push_uncertain`按2026-12-05规则自动对账；无投递清单的历史记录仍须核对，禁止盲目复建。
5. 修改已推送内容须新快照/新Edition; 原稿保留, 新稿上传后核对入选新闻、标题/简介、完整正文及图片数量/顺序, 再验证复推复用。API回读不替代手机视觉复核。

本次实修证据: `outputs/verification/2026-10-31/scope-and-gallery/`。原24条按同一主体标准保留17条、排除7条, 德比专题补齐10张正文照片; 原中文正文、原运行与旧Edition保持不变。

### 公众号推送前审稿

「公众号草稿 → 运行审核」对指定 Edition 审稿，结果显示稿件、问题片段和原文依据。CLI 使用 `club-news wechat review <edition-id>`。普通预览保持离线。

- `enforce` 在严重问题、模型失败或漏审时暂停当期草稿上传。修改成稿后生成新版 Edition 再推。若只是调用失败，可在原版点击「重新审核」或重试 `wechat push`。
- `observe` 仅记录报告，`off` 仅在手动运行时审稿。可从「配置中心 → 模型 API」切换。
- `auto_edit` 根据冻结原文自动修订新闻标题、正文、分享标题和摘要，并保留实际改法；队名、译名、事实或归属错误有依据即可纠正，不逐项转人工。技术故障按补推策略恢复，无法取得有依据的重大修正时记录处理失败。公众号草稿页可展开每版最近 10 次审核，完整报告保存在 `outputs/<date>/<club>/wechat/reviews/`，包含修改前后、复核理由和所用模型。修订版预览的文件名含 `.reviewed.html`。手动「运行审核」可以先查看拟修改内容。
- 已有回执的同内容复推复用回执。微信上传失败后的补推可复用同文稿与同配置的有效报告。审稿保存于当日 `wechat/reviews/`，草稿回执记录审核 Artifact ID。


2026-12-02 推送故障排查：先看微信节点 error_message，再看绑定 Edition 的 publication_records；历史运行失败不会被补推改成成功，运行详情会展示后续上传回执。`wechat_checkpoint` 按原始渲染与账号绑定保存修订状态，同 Edition 重试自动续接；已完成稿遇到40164等错误后可复用审核。不要删除检查点来反复重写原稿。审核汇总的 verification_method 区分全文审核和全文审核加独立确认修订，原审核及修改前后均保留。


## 审稿接口格式错误的恢复（2026-12-05）

审稿、重大问题复核和修订确认共用 JSON 调用入口，统一声明 JSON 输出。空响应、无效 JSON 或截断结果自动重试一次；重试仍失败保留 failed 审核记录。已有完整审核但修订确认失败时，再次推送会继续处理仍匹配当前文稿的已确认意见；部分审核失败则重新完成全部条目检查。当前模型以模型 API 页的“公众号审稿”用途分配为准，未指定连接时使用默认模型，不能仅根据已保存的连接名称判断实际调用者。

补推使用 `uv run club-news wechat push <该次运行绑定的edition-id>`，不重跑采集或覆盖原稿。成功以微信草稿接口回读和列表核对为准；保留原始失败历史。持续 HTTP 400、鉴权或配额错误仍按真实原因处理，不将接口失败视作审核通过。

2026-12-05 本机补推曾在 draft/add 发生代理链路断连，完整查询远端确认未创建后，保存 wechat_reconciliation 审计才恢复重试。本地 `.env` 的 `NO_PROXY` 加入配置中的微信 API 主机和回环地址，微信直连，其他模型接口仍沿用原代理；Web 需重启加载。该设置解决代理链路干扰，不改变公众号 IP 白名单规则。


## 草稿自动恢复与备用模型（2026-12-05）

保持 `club-news web` 常驻。共享推送入口在临时故障后登记 `wechat.push` 补推任务，默认依次等待60、180、600秒，重启继承等待时间和已用次数。只针对原 Edition 的稿件继续审稿/修订/上传，不重跑采集。任务在“最近操作”展开可查看每次事件；全局提示展示下次时间或需要处理的原因。`wechat.recovery_enabled=false` 可停用；延迟和对账间隔在 wechat.yaml 配置。

上传断连：有远端ID则直接回读；没有ID则完整分页查找唯一内容匹配。列表失败或不完整不会当作未建稿；两次完整查询均缺失并相隔至少60秒，才允许重传。内容相似但不一致、多个匹配、账号变化及旧记录无清单时需要处理，不删除草稿来强行重试。所有新上传必须经过标题、摘要、正文、图片身份及顺序的回读验收，失败保留远端ID，不再创建第二份。

备用模型：模型 API页→处理环节与模型分配→备用审稿→选择保存的连接或默认API→保存任务分配。备用与主审稿须不同，未配置时不自动选模型。只有主模型技术或输出校验失败才接手；重大事实问题仍按原文修订，不通过切模型逃避审核。两份审核均保留。密钥从各自环境变量读取，修改 .env 后重启Web。

持续鉴权、权限、IP白名单拒绝、远端内容不一致及补推次数耗尽在控制台提示。没有外部消息通知渠道；Web关闭期间不会执行延迟任务，重新启动后自动继续。原Job失败历史保留，当前送达结果查看草稿页回读验收。

开始审稿前已登记恢复保护；进程直接中断时，在 `app.job.max_runtime_minutes` 处理时限过后接手。正常捕获到模型或网络错误则立即采用较短的补推间隔。原来已确认上传的回执若返回40007，当前状态显示验收失败，并保留旧ID与故障提示，不假定是用户删除，也不以同一已送达版本盲目重建。
