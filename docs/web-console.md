# 本地 Web 管理控制台使用与接口说明

## 适用范围

0.11.0 控制台用于可视化和触发现有 Phase 1～16 能力，重点辅助 Phase 10 影子运行。它不是公网后台，不包含 Phase 17 发布，也不替代 YAML + Git 配置治理。

## 安装与启动

```powershell
uv sync --dev
Set-Location web
npm install
npm run build
Set-Location ..
uv run club-news web
```

前端要求 Node.js 20.19+。默认地址为 `http://127.0.0.1:8765`。可用 `--no-open` 禁止自动打开浏览器，或用 `--port` 修改本地端口。当前命令拒绝非回环 `--host`；若要远程访问，必须先设计真实认证、会话/CSRF、TLS 和最小权限，不能只移除该检查。

开发前端时可在另一个终端运行 `npm run dev`，Vite 会把 `/api` 代理到 `127.0.0.1:8765`。

## 页面与能力

| 页面 | 主要内容 |
| --- | --- |
| 总览 | 今日 Run、14 节点、Context、计数、信源健康和质量摘要 |
| 运行与节点 | Job/Stage/SourceRun、节点输入/输出/配置/副作用契约、耗时与统计 |
| 内容工作台 | Story 默认只显示可发布，支持全部/可发布/已翻译/未发布过滤；含原始发布时间/采集时间（按原文时间倒序）、发布层级与翻译状态配色、Fact/Evidence、NewsItem 原始 URL、Decision、Classification、Rank、Review |
| Edition 与产物 | Edition 模块、条目、RenderArtifact 下载/预览和重新渲染 |
| 信源与发现 | Source 卡片含最新一次健康检测时间与「测试」按钮（单次真实抓取不落库）、「生成健康快照」按钮；Health、Reliability、Candidate 与 Discovery 操作 |
| 转会 / 比赛 | Transfer Case/Claim/Probability、Fixture、Callup 与结构化录入 |
| 质量与实验 | Evaluation、质量目标、A/B 实验和裁决入口 |
| 公众号草稿 | 公众号草稿推送记录（edition_id/external_id/重试/错误）+ Edition 列表；预览 / 推送 / 删除草稿（`wechat.preview/push/list/delete`） |
| 配置中心 | Pydantic 有效配置和 Schema 的脱敏只读视图 |
| 操作队列 | 49 个操作能力映射（`wechat get`/`calibrate` 仅保留 CLI，`wechat publish` 需 `publish_mode: manual`）、Operation 状态、锁、快照、DB revision |

## API 速查

| 方法与路径 | 用途 |
| --- | --- |
| `GET /api/v1/health` | 进程健康与版本 |
| `GET /api/v1/meta` | 俱乐部、49 个能力、14 节点、配置 hash、DB revision、feature flags |
| `GET /api/v1/dashboard` | 指定 club/date 总览 |
| `GET /api/v1/runs[/{id}]` | Job/Stage/SourceRun 列表与详情 |
| `GET /api/v1/stories[/{id}]` | Story 列表（`scope=all|publishable|translated|hold`，默认 publishable，按原文时间倒序）及事实、证据、来源、决策、排序详情 |
| `GET /api/v1/editions[/{id}]` | Edition、模块、条目和渲染产物 |
| `GET /api/v1/publications` | 公众号草稿推送记录（按 club/date 过滤） |
| `GET /api/v1/artifacts/{id}` | 在输出根目录白名单内下载 RenderArtifact |
| `GET /api/v1/config` | 脱敏有效配置、Schema、hash 和来源文件 |
| `GET /api/v1/sources` | Source、候选、健康度和可靠度 |
| `GET /api/v1/transfers` | Case、Claim、Outcome、概率快照 |
| `GET /api/v1/matches` | Fixture 与国家队征召 |
| `GET /api/v1/quality` | 质量目标、评测和实验 |
| `GET /api/v1/runtime` | progress、活动锁和输入快照 |
| `GET/POST /api/v1/operations` | 操作列表与入队 |
| `GET /api/v1/operations/{id}/events` | SSE 操作事件 |

交互式契约位于 `/docs`，OpenAPI JSON 位于 `/openapi.json`。

## 操作请求

写操作只接受能力注册表中的 `operation_id`，返回 `202 Accepted`。示例：

```powershell
$headers = @{
  "Idempotency-Key" = "normalize-inter-20260813"
  "X-Club-News-Actor" = "local-admin"
  "X-Club-News-Role" = "operator"
}
$body = @{
  operation_id = "pipeline.normalize"
  club_id = "inter"
  business_date = "2026-08-13"
  parameters = @{}
  reason = "shadow run repair"
} | ConvertTo-Json
Invoke-RestMethod -Method Post -Uri http://127.0.0.1:8765/api/v1/operations -Headers $headers -ContentType application/json -Body $body
```

相同 `Idempotency-Key` 返回原 Operation，不重复执行。操作状态为 `queued → running → success|failed`；服务重启时遗留 `running` 会重排为 `queued`。操作、事件和审计分别保存在迁移 0019 的三张表中。当前不支持安全取消；运行中的操作只能等待完成，失败后按新 Operation 重试。

## 本地角色

角色顺序为 `viewer < operator < editor < config_admin < system_admin`。浏览器默认使用本地管理员身份。请求头身份只适用于回环单用户审计，不能作为远程认证方案。

## 故障排查

- 页面 404 或只看到 API：确认 `web/dist/index.html` 存在；重新执行 `npm run build`。
- API 启动失败：运行 `uv run club-news config validate` 和 `uv run club-news db status`。
- 操作长时间 queued：检查控制台 Operation 详情和服务进程；重启会自动恢复运行中操作。
- Run 显示成功但新闻不完整：必须检查 SourceRun。all-failed/partial 已传播到 Job 状态并触发公众号自动推送降级；required Source 单独识别仍是已知缺口。
- Artifact 404：确认数据库记录状态为 done，且文件真实位于配置的 `outputs` 根目录内。
- 配置值不可编辑：这是 0.11.0 的设计边界；在 YAML 中修改、校验并通过 Git 评审。
