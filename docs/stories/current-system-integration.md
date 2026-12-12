# M0 集成核查 · 2026-12-13

基线 main 9905ad4，独立 worktree，uv sync --dev，Python 3.12.4。README、需求评审、架构、路线图、演进、系统参数、运维手册和模块设计的共同边界是配置驱动、来源可追踪、程序确定性决策和人工发布。此次单独增量，不启动赛前项目。

* club-news 由 Typer cli.py 进入 jobs/runner.py，run 从 collect 到 wechat 共 14 节点。config/app.yaml 为北京时间 08:00、回溯 30 小时，实际触发靠外部调度。job_locks 互斥，JobRun、执行报告、progress.json 和 resume-from 支持排错续跑。web 为本机 FastAPI + React，RBAC、operation_requests 和 Worker 管理队列及草稿补偿。
* config/sources.yaml 启用 Inter 官网、FCInterNews、Football Italia。sources/http.py 使用 httpx、公共地址检查、限速、退避重试（默认 2 次）、响应上限。官网用 inter_official 的 Next 数据和 extract_article_text，另有 RSS。inter_web_search 禁用，候选信源发现不提供通用检索。本次单设 SearchProvider，未配置只能固定页或人工 URL，摘要不入证据。
* config/ai.yaml 实际为 OpenAI 兼容 deepseek-chat，密钥来自环境，120s，8192 tokens。ai/review_api.py 使用 JSON 对象、stop、一次纠错，未暴露原始响应和用量。故事复用配置对象和 SDK，单独记录响应、用量并控制总尝试次数。连接探测成功。
* SQLAlchemy/SQLite + Alembic 0001–0020 已有 NewsItem、Story、输入快照、Edition 和发布回执。旧 Story 是新闻聚类。新栏目用独立本地 JSON 目录、原子替换和进程锁，不改变数据库或旧状态。复用配置路径、Typer，单独提供本地命令。无需启用 Web 权限或调度。
* 旧 wechat/ 模板、图片上传、outputs/日期/俱乐部 和自动草稿仅属新闻。样稿有六章及参考链接，空白 V2 有三章示意、内嵌斜纹。以空白母版为准，仅生成可复制正文与本地预览，样稿不登记发布。
* uv run pytest -q tests/test_runner_cards.py::test_run_pipeline_end_to_end 通过（2.08s），fixture 注册采集、逐节点成功、执行报告、HTML 卡片和锁释放均断言。无在线推送。新 checkout 首次全套 317 通过 2 失败（Web 静态资源、临时配置缺 contexts.yaml），详见验收报告。
* 复核官网 robots 允许，英文 inter-115 可直读。沿用 docs 下 inter_official_news Dossier，仅公开新闻详情做私人研究，遵循 [使用条款](https://www.inter.it/en/terms-and-conditions)，不取会员内容、不复用图片、原文仅本地证据。FIGC robots 允许，授权范围尚未确认。名人堂、UEFA、FIGC、Lega 等不自动启用，接入须另做 Dossier。
