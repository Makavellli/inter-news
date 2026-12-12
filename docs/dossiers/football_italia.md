# Source Dossier：Football Italia

## 基本信息

- Source ID：`football_italia`
- 名称：Football Italia
- 首页：<https://football-italia.net/>
- 国米 RSS：<https://football-italia.net/category/teams/inter/feed/>
- 验证日期与方式：2026-12-12，HTTP 请求、feedparser 解析与现有 CLI 测试。
- 当前配置：`type: webpage`、`enabled: false`、`verification_status: pending`；仍为占位信源。

## 技术验证

- 首页与国米 RSS 均返回 HTTP 200，RSS 类型为 `application/rss+xml; charset=UTF-8`，UTF-8 编码。
- RSS 返回 20 条，包含标题、文章链接、GUID、带 UTC 偏移的 pubDate、作者、摘要及 `content:encoded` HTML 正文，无需 JavaScript。
- RSS 仅为国米栏目标签，可能含国家队或其他球队交叉报道，不能代替主体范围审核；转载仍须追溯其引用的原始来源。
- 现有 `club-news source test football_italia` 返回 `no adapter for source 'football_italia' (type webpage)`，项目没有该站网页适配器。
- 若后续取得适用授权，可评估复用通用 RSS 适配器；当前通用适配器只保存 RSS 摘要，不提取 `content:encoded` 正文和作者，不能把技术连通认作完整采编接入验收。
- 本次没有将该站新闻写入生产库，没有调用 LLM 或生成草稿。

## 合规与使用边界

- robots：<https://football-italia.net/robots.txt>，`User-agent: *` 下 `Allow: /`，禁止 wp-admin、wp-login、xmlrpc、trackback 等路径；国米 RSS 未被路径规则禁止。
- robots 同时以 `License` 注释及 `tdl` 引用 <https://m4ow.uk/socw/2.txt>。路径可访问不代表流水线所需的处理与再利用已经获准。
- 所引条款第 4.5 节限制非搜索索引用途的系统性或定期下载，并限制修改、发布和衍生使用；第 7 节限制未经书面授权、与搜索索引无关的抓取、摄取和使用。本站适用于本项目的独立授权尚未取得或确认。
- 猜测的 `/terms-and-conditions/` 返回 404，未将该地址作为有效条款来源；使用上方 robots 实际引用的许可记录核查结论。
- 允许保存、中文改写、图片再利用与公众号发布的权限：待取得明确授权，不由 RSS 公开可访问推定。
- 联系/授权记录：暂无。

## 启用结论

保持 **Disabled / Pending**。技术上存在可解析的国米 RSS，但现有配置不能采集，且未确认覆盖定期采集、AI 改写与公众号输出的适用授权。取得相应授权后再完成适配、离线回归和真实采集验收，再启用；不将该站当作权威必需源。
