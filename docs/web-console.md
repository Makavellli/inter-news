# 本地 Web 管理控制台使用与接口说明

2026-12-05：模型 API 的处理环节分配新增“备用审稿”，可选择已保存连接或默认 API；主模型技术失败后接手，主模型发现的问题仍须修订。全局“草稿自动恢复状态”显示次数、下次补推和需要处理的原因，“最近操作”可展开每次补推事件。页面可见时每10秒更新。自动补推依赖 Web 服务持续运行，关闭后任务保留，重启继续。公众号列表仅在回读验收后显示已送达；历史缺少清单的回执显示待核对。

## 适用范围

0.11.0 控制台用于可视化和触发现有 Phase 1～16 能力，重点辅助 Phase 10 影子运行。控制台仅允许回环访问；已包含公众号草稿和受 `publish_mode` 闸门保护的人工发布切片，其余 Phase 17 能力仍规划，静态配置继续由 YAML + Git 治理。

## 安装与启动

Windows 可双击项目根目录的 `start-webui.cmd`，或在 PowerShell 执行 `./start-webui.cmd`。需要先安装 uv 与 Node.js 20.19+；脚本会定位项目目录、按锁文件准备 Python 依赖，在首次启动或前端依赖配置变化时执行 `npm ci`，安装可能需要数分钟，期间会显示明确提示。新启动时默认重新构建前端，然后启动控制台并自动打开浏览器。保留启动窗口，按 `Ctrl+C` 停止服务。

如果端口已有健康的新闻控制台服务，再次点击快捷方式会直接打开现有页面，不重新安装依赖、构建或启动第二个进程。识别检查直接连接回环地址，不经过系统代理；其他程序占用端口、接口不健康或无法识别时仍提示端口不可用，不结束已有进程。更新代码后使用页面的重启功能或正常停止旧服务再启动，重复点击快捷方式本身不会替换已运行的代码。

```powershell
./start-webui.cmd -Port 8766
./start-webui.cmd -NoOpen
./start-webui.cmd -SkipBuild  # 沿用已构建页面；修改前端后不要使用
./start-webui.cmd -PrepareOnly  # 仅准备依赖与构建，不启动服务
```

也可保留手动启动方式：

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

修改项目根目录的 `.env` 后，在「配置中心 → 模型 API」点击「重启 Web 服务」。控制台会等待新进程启动并自动刷新密钥状态。操作队列正在执行任务时，等当前任务结束后再试。页面重启沿用启动参数和已构建的静态资源。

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
| 公众号草稿 | 公众号草稿推送记录（edition_id/external_id/重试/错误）+ Edition 列表；预览 / 推送 / 删除草稿与人工正式发布（`wechat.preview/push/list/delete/publish`；发布默认被 draft 闸门拒绝，状态/恢复已修，真实正式发布未验收） |
| 配置中心 | 管理模型 API 连接、输出预算和任务分配，查看其他有效配置的脱敏视图 |
| 操作队列 | 49 个操作能力映射（`wechat get`/`calibrate` 仅保留 CLI，`wechat publish` 需 `publish_mode: manual`）、Operation 状态、锁、快照、DB revision |

## 内容工作台：排序解释与人工纠偏（2026-10-10）

选择俱乐部和业务日期，打开 Story 后可查看当日层级、编辑优先级、栏目、分项取值/权重/贡献分、强规则说明和当日人工历史。内容列表仍按原文时间排序；该计算记录不等于最终公众号阅读序号。

操作顺序：

1. 点击置顶层级、提升、降权、隐藏、换栏目或恢复自动；表单预填目标与动作，可修改原因与参数后提交。
2. 操作队列成功后，点击“重算当日排序”，完成后刷新；最新有效层级动作和最新换栏目动作分别生效，隐藏可用 reset 解除，旧记录保留审计。
3. 点击“生成调整版 Edition”：沿用该日期最新参考 Edition 的 Profile/input_snapshot_id，使用独立 review-* profile_version。没有当日 Edition 时该按钮禁用；快照之外的新稿不会自动补入。
4. 在公众号草稿页预览并推送新 Edition。已有草稿不会自动随人工动作更新；生成调整版不会触发完整 run 的自动上传。

pin 调整优先层级，不保证成为头条；最终还经过可信度、栏目容量、比赛日以及阅读叙事规则。配置中心仍只读，精确拖拽位置、分组采集和 Prompt 编辑器尚未实现。详细目标与验收见 [产品计划](design/editorial-workbench-product-plan.md)。

CLI 对应方式（替换尖括号占位符）：

```powershell
uv run club-news review --club inter --date <date> --story <story-id> --action boost --operator editor --reason "优先呈现新进展"
uv run club-news review --club inter --date <date> --story <story-id> --action reset --operator editor --reason "恢复自动"
uv run club-news rank --club inter --date <date>
uv run club-news compose --club inter --date <date> --profile daily-default --profile-version review-001 --input-snapshot <snapshot-id>
uv run club-news wechat preview <new-edition-id>
uv run club-news wechat push <new-edition-id>
```

## API 速查表

公众号草稿页进入时会同时加载当前俱乐部/业务日期的发布记录与 Edition；失败记录也应显示。右上角刷新及连接重试同时重载总览和当前页面数据。2026-10-10 修复了原先遗漏该页请求、后台有记录而界面空白的缺陷；前端重新构建后需刷新浏览器加载新资源。

| 方法与路径 | 用途 |
| --- | --- |
| `GET /api/v1/health` | 进程健康与版本 |
| `POST /api/v1/runtime/restart` | 本地系统管理员请求重启由 `club-news web` 启动的服务，当前操作运行中时返回 409 |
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
- Run 显示成功但新闻不完整：必须检查 SourceRun。all-failed 已终止流水线；partial 保留降级状态并继续审稿和上传成功采集稿件；required Source 单独识别仍是已知缺口。
- Artifact 404：确认数据库记录状态为 done，且文件真实位于配置的 `outputs` 根目录内。
- 配置值不可编辑：这是 0.11.0 的设计边界；在 YAML 中修改、校验并通过 Git 评审。

### 微信节点状态

运行与总览依据实际阶段结果展示：未开启自动推送、接入关闭、缺少密钥、预演时显示“已跳过”；部分信源失败不再触发跳过，运行详情直接展示跳过原因。实际上传成功的节点保留草稿 `draft_media_id` 回执；旧 SUCCESS 无回执的历史节点显示“待核对”，请查公众号草稿推送记录。补推不改写原运行历史。
