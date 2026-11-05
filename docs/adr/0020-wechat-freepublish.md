# ADR-0020：微信公众号正式发布（人工触发）

- 状态：Accepted（已实现，Unreleased；2026-10-03 修复状态与恢复）
- 日期：2026-09-16
- 关联：ADR-0018（草稿箱对接）

## 背景

草稿经人工复核后可提交微信 `freepublish/submit`，通过 `freepublish/get` 查询异步任务。这里接入的是图文发布接口，不能把接口成功等同于向订阅者群发消息；消息群发仍不在本切片范围内。

2026-10-03 核查发现旧实现把状态 0 当成缺失值、把 1 当作失败、把 2/3 当作成功，并在轮询恢复时重复 submit。已按[微信官方发布状态查询文档](https://developers.weixin.qq.com/doc/service/api/public/api_freepublish_get.html)修复并增加离线回归。真实账号联调仅验证草稿，未触发正式发布。

## 决策

- 只允许人工 `club-news wechat publish <edition_id>` 或 Web `wechat.publish`；`run` 永不自动正式发布。
- 配置闸门默认 `publish_mode: draft`；只有人工改为 manual 才放行。人工发布仍需完整编辑复核。
- 新提交只允许 `status=pushed` 且有远端草稿 ID。published、failed、deleted、publish_failed、publish_unknown 等状态拒绝提交；发布记录的账号指纹与当前凭据不一致时拒绝。
- 官方状态：0 成功、1 发布中、2 原创失败、3 常规失败、4 审核不通过、5 用户删除、6 系统封禁。仅 0 写 published 与文章 URL；2～6 记 publish_failed，未知值继续查询至超时，不推断成功。
- 非幂等 submit 前先持久化 publish_unknown 意图，收到 publish_id 后持久化 publishing。该提交边界也会提交调用方会话内待写数据，确保进程退出后可恢复；不依赖调用方最终 commit。
- publishing 重跑只沿用既有 publish_id 查询，不重新 submit；轮询超时或查询出错仍保留 publishing。publish_unknown 表示提交结果不确定，禁止盲重试，须在公众平台核对。
- 复用迁移 0020 的 publication_records（status 为字符串）；新增中间态无需 Schema 变化。external_id 保留草稿 ID，external_url 保存文章 URL，payload 保存 publish_id/publish_status。
- 密钥仍只从环境变量读取；HTTP URL 日志脱敏，传输异常不携带凭据 URL 进入审计。

## 后果与边界

- 恢复查询不会重复提交；远端成功但本地提交失败可保留持久化意图，代价是结果不确定时必须人工对账。尚无自动对账/重置命令。
- 已确认终态失败的记录不能直接重试发布；应核对失败原因，修正并重新生成/推送草稿。
- 正式发布真实账号验收仍未执行；当前本地 publish_mode 保持 draft。接口权限、额度与审核结果以微信后台/官方接口响应为准。
- 多公众号、定时发布、向订阅者群发消息、更正与撤回仍属后续规划。
