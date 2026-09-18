# ADR-0020：微信公众号正式群发（人工触发）

- 状态：Accepted（已实现，Unreleased，2026-09-16）
- 日期：2026-09-16
- 关联：ADR-0018（草稿箱对接）

## 背景

ADR-0018 把草稿箱定为边界，正式群发留给单独决策。草稿推送链路稳定后，需要打通"草稿 → 正式群发"最后一步，减少登录公众平台手动点击的环节。微信 `freepublish/submit` 提交后是异步任务，需要用 `freepublish/get` 轮询 `publish_status` 才能拿到文章 URL；且正式群发对订阅者不可撤回，错误发布的代价远高于漏发。

## 决策

- **只允许人工触发，不提供全自动群发**：新增 `club-news wechat publish <edition_id>` 命令与 Web 能力 `wechat.publish`（risk=high, permission=editor）；`run` 流水线的 `wechat` 节点仍只推草稿，永不自动群发。
- **配置闸门 `publish_mode`**：`config/wechat.yaml` 默认 `draft`（`wechat publish` 直接拒绝执行）；只有人工把 `publish_mode` 改为 `manual` 后才允许发布。闸门与发布动作分离，避免误操作。
- **前置条件**：Edition 必须已成功推送草稿（`publication_records` 存在 `status=pushed` 且有 `external_id`）；已 `published` 的 Edition 拒绝重复群发。
- **异步轮询到终态**：提交得到 `publish_id` 后按 `publish_poll_interval_seconds`（默认 3s）轮询，超时 `publish_poll_timeout_seconds`（默认 120s）返回 `publishing` 中间态，`publish_id` 记入 `payload` 供后续查询，不算失败。
- **状态语义**：`publish_status` 0/3 视为成功；2（原创声明失败但已发布）视为成功并记 `last_error` 警告；1 记 `publish_failed`；其余继续轮询。
- **复用发布审计表**：不新增迁移；`publication_records.status` 扩展 `publishing/published/publish_failed`，文章 URL 写 `external_url`，`publish_id` 入 `payload`。`(edition_id, channel_id)` 幂等语义不变。
- **密钥边界不变**：仍只从 `WECHAT_APP_ID`/`WECHAT_APP_SECRET` 环境变量读取，不落 YAML。

## 后果

- 优点：草稿复核后一条命令完成群发并自动回填文章链接；发布状态全程可审计、可重试（`publish_failed` 后可重新 `publish`）。
- 代价：`freepublish/submit` 要求已认证订阅号/服务号且 API 有发布频率与群发次数（每天/每月）限制，超限会以 `errcode` 业务错误暴露。
- 风险：轮询超时后进程退出，`publishing` 中间态需要人工用 `publish_id` 查询微信后台确认；模板或内容违规会被微信审核拒绝（`publish_status=1`），需按 `last_error` 中的原始响应排查。
- 不改变既有边界：多公众号/定时群发/更正与撤回流程仍属 Phase 17 后续。
