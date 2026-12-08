# ADR-0017：本地 Web 管理控制台与持久化操作队列

- 状态：Accepted（0.11.0 已实现，2026-08-13）
- 日期：2026-08-13

## 背景

Phase 1～16 已形成 44 个 CLI 叶子能力和 13 节点流水线，但日常影子运行需要在 CLI、SQLite 与输出目录之间切换，难以连续检查 SourceRun、Story→Fact→Evidence、Edition、质量指标和人工动作。项目需要可视化入口，同时不能把业务逻辑复制到前端、改变 YAML 事实源或提前进入 Phase 17 发布。

## 决策

- 在模块化单体内增加 FastAPI 适配器与 React/TypeScript/Vite SPA；`club-news web` 只监听回环地址，并由同一 Python 进程托管构建后的静态文件和 `/api/v1`。
- Web 后端直接复用现有 pipeline/application 函数，不解析 CLI 文本，不接受任意命令、SQL、Shell 或文件路径。
- 以白名单能力注册表描述 44 个既有 CLI 叶子能力，并以节点注册表描述 13 个阶段的输入、输出、配置和副作用。只读能力由对应资源视图提供，写能力经统一操作接口执行。
- 使用迁移 `0019` 增加 `operation_requests`、`operation_events`、`audit_events`；长操作进入 SQLite 持久化队列，由单 Worker 串行执行，支持幂等键、重启重排队和 SSE 事件读取。
- 第一版采用本地请求头身份和五级 RBAC，只作为回环单用户模式的审计身份；远程访问在真实认证、会话/CSRF 和最小权限完成前明确禁用。
- 配置中心保持只读，YAML + Pydantic + Git 仍是静态配置唯一事实源；密钥脱敏后展示有效配置，实验写回继续沿用现有受控能力。
- RenderArtifact 只能通过数据库 ID 和 `outputs` 根目录白名单访问；浏览器不能传入或读取任意本地路径。
- 修正流水线输出路径中的 `inter` 硬编码，统一使用 `club_id`；不改变现有 Inter 目录结构。
- Phase 17 发布、配置草稿/审批、多用户远程部署和分布式基础设施不因控制台引入而获批。

## 后果

2026-11-26 增加本地 Web 重启。`club-news web` 的启动进程在收到指定退出码后重新启动服务子进程，沿用原端口和启动参数并重新读取 `.env`。仅允许本地系统管理员发起请求，运行中的队列操作完成后才允许重启。页面通过健康接口确认新实例就绪。

2026-10-10 查询适配修复：公众号草稿页同时请求当前 club/date 的 publications 与 editions，包含失败推送记录；刷新与连接重试重载当前页面数据及总览。修复原先只渲染组件、遗漏数据请求而始终空白的问题，不改变业务状态或新增 Schema。

- 优点：同一套业务能力可从 CLI 或 UI 使用；影子运行、证据追溯和人工审阅集中呈现；长任务状态可恢复、可审计；部署仍为单机 SQLite。
- 代价：新增 Node 前端构建步骤、FastAPI/uvicorn 依赖和三张运行表；单 Worker 吞吐受限，但与当前单机规模一致。
- 风险：本地请求头身份不适用于远程部署，因此 CLI 强制回环监听，API 元数据明确 `remote_access=false`。
- 兼容性：原 CLI、YAML、SQLite 业务表与 `outputs/<date>/<club>/` 继续有效；控制台只增加适配层和操作记录。

## 未关闭的既有边界

- 2026-09-18 已传播 all-failed 为 Job `FAILED`、partial 为 `PARTIAL_SUCCESS` 并禁止本次自动推草稿；required Source/续跑健康度仍待收口，控制台继续展示 SourceRun。
- `run --dry-run` 已隔离产物到 `outputs/dry-run/<run-id>/` 并跳过微信请求（2026-10-03 修复）；仍执行采集 HTTP 与 LLM。
- `report` 与 `cards` 仍有兼容期重复渲染。
- 排序权重、转会概率和可靠度仍需 Phase 10 影子运行样本校准。

这些问题属于现有主业务收尾，不由 UI 隐藏，也不在本 ADR 中改变业务语义。
