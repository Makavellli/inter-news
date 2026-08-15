# 每日运行手册（Shadow Run）

## 目标

通过 7～14 天影子运行验证采集、去重、Story、Fact、评分与日报质量，达标后进入 MVP 1.0。

## 每日流程

可选控制台入口：确认 Node.js 20.19+，先在 `web/` 执行 `npm install && npm run build`，再在仓库根目录执行 `uv run club-news web`。浏览器默认打开 `http://127.0.0.1:8765`。控制台用于查看和触发现有能力，不替代本手册中的 SourceRun 人工核查和 Phase 10 质量门槛。

1. 采集与全流水线：`uv run club-news run --club inter --date $(Get-Date -Format yyyy-MM-dd) [--since-hours N]`（13 节点：collect→…→score→classify→context→rank→edit→report→cards；`--since-hours` 决定采集与日报时间窗，默认 `app.job.lookback_hours`）。中文编辑失败的单篇会标记 `edit_status=error` 并计入运行日志，不中断整条流水线；日报只纳入窗口内采集的 Story，栏目内按原文发布时间倒序。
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

为 Phase 17 提供校准证据时，人工模板还应记录当天 Context、期望模块、球队范围、排序调整及转会 Claim 后续结果；Phase 13 起 Context/Rank/Review、Phase 14 起 TransferCase/Claim/Outcome、Phase 15 起 ReliabilitySnapshot 已自动入库，可直接用于排序满意度与可靠度标注。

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

密钥只从环境变量读取；`.env` 不提交，样例见 `.env.example`。
## 已知限制

- 控制台当前只支持回环单用户模式；请求头角色用于本地审计，不是真实远程认证，不得改成公网监听。
- 配置中心为脱敏只读视图；静态配置仍通过 YAML + Git 评审。`web/dist` 为本地构建产物，不提交 Git。

- Inter 列表仅抓取单页，补漏依赖高频运行；Phase 10 观察期验证召回。
- FCInterNews 全文保留为个人研究用途；商业化需联系编辑部。
- `CodexProvider` 尚未在 CI 启用，事实抽取默认使用规则 + MockProvider。
- Phase 11/12/13/14/15/16 已可用：EditionSpec、输入快照重放、多 Profile/多模板渲染、Story 分类 + Context + 排序 + 人工 review、转会 Claim 账本与概率快照、信源候选发现与 Dossier 审批、健康度与可靠度快照、比赛/国脚数据、A/B 权重实验（自我进化）。
- Phase 13 排序权重、Phase 14 概率模型与 Phase 15 可靠度均为待校准初值，需影子运行标注集/Outcome 积累；Phase 16 赛程/征召数据当前靠确定性录入，尚未接第三方 Provider；公众号/音视频和发布适配器仍为 Phase 17 规划。
- 输入快照按内容 hash 幂等复用；同一身份且内容一致的重新 compose 直接复用原 Edition，不覆盖旧版本。被 Edition/Render 引用的 Artifact 受保留策略保护。
- `run --dry-run` 当前会回滚数据库事务，但渲染文件可能已经写入 `outputs/`；不要把它当成完全无副作用的预览。
- required/optional Source 与权威源失败后的 `DEGRADED` 发布闸门尚未完整实现；Phase 10 人工审核期间需检查 SourceRun。
- `report` 阶段当前会渲染卡片，完整 `run` 随后还会执行 `cards` 阶段；结果应幂等，但存在重复工作。
