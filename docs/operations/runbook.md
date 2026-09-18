# 每日运行手册（Shadow Run）

## 目标

通过 7～14 天影子运行验证采集、去重、Story、Fact、评分与日报质量，达标后进入 MVP 1.0。

## 每日流程

可选控制台入口：确认 Node.js 20.19+，先在 `web/` 执行 `npm install && npm run build`，再在仓库根目录执行 `uv run club-news web`。浏览器默认打开 `http://127.0.0.1:8765`。控制台用于查看和触发现有能力，不替代本手册中的 SourceRun 人工核查和 Phase 10 质量门槛。

1. 采集与全流水线：`uv run club-news run --club inter --date $(Get-Date -Format yyyy-MM-dd) [--since-hours N]`（14 节点：collect→…→score→classify→context→rank→edit→report→cards→wechat；`wechat` 末节点在 `config/wechat.yaml` 的 `auto_push: true` 且已配置密钥时自动推送草稿，否则静默跳过；`--since-hours` 决定采集与日报时间窗，默认 `app.job.lookback_hours`）。中文编辑失败的单篇会标记 `edit_status=error` 并计入运行日志，不中断整条流水线；日报只纳入窗口内采集的 Story，栏目内按原文发布时间倒序。
2. 检查执行报告：`outputs/<date>/<club>/execution-report.json`，确认所有 stage 为 ok；还必须检查该 Job 的 `source_runs` 或采集日志，当前完整 `run` 尚未把 all-failed/required Source 失败完整传播为 Job 失败/降级，不能只看 stage=ok。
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

### 自动推送（需要 AppID/AppSecret）

- 前置条件：把 `WECHAT_APP_ID` / `WECHAT_APP_SECRET` 写入本地 `.env`（不提交）；在微信公众平台「设置与开发 → 基本配置」重置/生成 AppSecret，并把出口公网 IP 加入白名单。API 草稿接口只对已认证的订阅号/服务号开放，个人主体或未认证账号会被回收权限，此时改用下方人工搬运。
- `run` 流水线在 `cards` 之后执行 `wechat` 末节点：`auto_push: true` 时自动把最新 Edition 推送为公众号草稿并写 `publication_records`；`auto_push: false` 或未配置密钥时静默跳过。发布降级：本次运行只要有信源采集失败（SourceRun FAILED），自动推送会跳过并在执行报告标注原因（Job 记 `PARTIAL_SUCCESS`）；全部信源失败时流水线在 `collect` 后终止、Job 记 `FAILED`。人工 `wechat push` 不受该降级限制，推送前请自行核查 SourceRun。
- 手动命令：
  - `uv run club-news wechat preview <edition-id>`：只渲染本地 HTML，不请求微信；
  - `uv run club-news wechat push <edition-id> [--issue-no N] [--cover-image-url URL]`：上传封面与正文图片并新增草稿，返回 `media_id`；
  - `uv run club-news wechat list|get|delete <media_id>`：查询/查看/删除草稿箱。
- 正式群发（人工触发，ADR-0020）：把 `config/wechat.yaml` 的 `publish_mode` 改为 `manual` 后，执行 `uv run club-news wechat publish <edition-id>`（或在控制台「公众号草稿」页点「正式群发」）提交草稿正式群发并轮询到终态；命令会拒绝未推草稿/已发布的 Edition。`publish_status=2`（原创声明失败）视为已发布并记录警告；轮询超时返回 `publishing` 中间态，`publish_id` 记录在 `publication_records.payload`，可到公众平台后台确认。群发不可撤回，发布前务必完成预览复核。默认 `publish_mode: draft` 时命令直接拒绝执行。
- 产物：`outputs/<date>/<club>/wechat/<edition-id>.html`；推送状态可在管理控制台「公众号草稿」页查看。
- 时间窗与排序：`run`/`compose` 用 `--since-hours` 限定采集时间窗，Edition 与公众号草稿只纳入窗口内 Story（默认 `app.job.lookback_hours`）；比赛日时比赛结果优先作头条，比赛中心/发布会/采访模块排在转会等之前，比赛类条目按“结果→事件→球员反应→发布会→名宿言论”叙事顺序排列。
- 人工复核：预览 HTML 时重点核对模块顺序、头条是否为比赛结果、是否有同一新闻在头条与正文模块重复。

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
- 配置中心为脱敏只读视图；静态配置仍通过 YAML + Git 评审。`web/dist` 为本地构建产物，不提交 Git。

- Inter 列表仅抓取单页，补漏依赖高频运行；Phase 10 观察期验证召回。
- FCInterNews 全文保留为个人研究用途；商业化需联系编辑部。
- `CodexProvider` 尚未在 CI 启用，事实抽取默认使用规则 + MockProvider。
- Phase 11/12/13/14/15/16 已可用：EditionSpec、输入快照重放、多 Profile/多模板渲染、Story 分类 + Context + 排序 + 人工 review、转会 Claim 账本与概率快照、信源候选发现与 Dossier 审批、健康度与可靠度快照、比赛/国脚数据、A/B 权重实验（自我进化）。
- Phase 13 排序权重、Phase 14 概率模型与 Phase 15 可靠度均为待校准初值，需影子运行标注集/Outcome 积累；Phase 16 赛程/征召数据当前靠确定性录入，尚未接第三方 Provider；公众号草稿箱（新增/查询/删除草稿）与人工触发的正式群发（`wechat publish`，ADR-0020）已实现；定时群发、撤回与多频道发布适配器仍为 Phase 17 规划。
- 输入快照按内容 hash 幂等复用；同一身份且内容一致的重新 compose 直接复用原 Edition，不覆盖旧版本。被 Edition/Render 引用的 Artifact 受保留策略保护。
- `run --dry-run` 当前会回滚数据库事务，但渲染文件可能已经写入 `outputs/`；不要把它当成完全无副作用的预览。
- required/optional Source 与权威源失败后的 `DEGRADED` 发布闸门尚未完整实现；Phase 10 人工审核期间需检查 SourceRun。
- `report` 阶段当前会渲染卡片，完整 `run` 随后还会执行 `cards` 阶段；结果应幂等，但存在重复工作。
