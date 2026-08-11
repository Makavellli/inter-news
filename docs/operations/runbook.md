# 每日运行手册（Shadow Run）

## 目标

通过 7～14 天影子运行验证采集、去重、Story、Fact、评分与日报质量，达标后进入 MVP 1.0。

## 每日流程

1. 采集与全流水线：`uv run club-news run --club inter --date $(Get-Date -Format yyyy-MM-dd)`
2. 检查执行报告：`outputs/<date>/inter/execution-report.json`，确认所有 stage 为 ok。
3. 人工审核 `daily-news.md`，填写 `docs/templates/daily-evaluation.md` 或生成 Gold Set JSON。
4. 录入评测：`uv run club-news evaluate --club inter --date <date> --gold <gold.json>`
5. 查看指标：`uv run club-news quality --club inter`
6. 发现问题时回灌 fixture，并更新对应规则版本。
7. 中文润色校验：`run` 已自动执行 `edit`；如需重做运行 `uv run club-news edit --club inter`。后端在 `config/ai.yaml` 选择（mock/codex/openai_compat），密钥放环境变量或本地 `.env`。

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

- Inter 列表仅抓取单页，补漏依赖高频运行；Phase 10 观察期验证召回。
- FCInterNews 全文保留为个人研究用途；商业化需联系编辑部。
- `CodexProvider` 尚未在 CI 启用，事实抽取默认使用规则 + MockProvider。
