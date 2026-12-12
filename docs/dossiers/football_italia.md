# Source Dossier：Football Italia

## 基本信息

- Source ID：`football_italia`
- 名称：Football Italia
- 首页：<https://football-italia.net/>
- 国米 RSS：<https://football-italia.net/category/teams/inter/feed/>
- 验证日期与方式：2026-12-12，HTTP 请求、feedparser 解析与现有 CLI 测试。
- 当前配置：`type: rss`、`enabled: true`、`verification_status: verified`；技术验证完成，按用户明确指令启用。

## 技术验证

- 首页与国米 RSS 均返回 HTTP 200，RSS 类型为 `application/rss+xml; charset=UTF-8`，UTF-8 编码。
- RSS 返回 20 条，包含标题、文章链接、GUID、带 UTC 偏移的 pubDate、作者、摘要及 `content:encoded` HTML 正文，无需 JavaScript。
- RSS 仅为国米栏目标签，可能含国家队或其他球队交叉报道，不能代替主体范围审核；转载仍须追溯其引用的原始来源。
- 首次核查时网页占位配置返回 `no adapter`；本次改为 RSS，复用通用适配器，无专用网页抓取或浏览器依赖。
- 从 `content:encoded` 提取完整正文，保留段落、标题、列表与换行；移除脚本、样式、嵌入框架及图注文字，避免旧照片说明混入新闻事实。正文首张有效 HTTP(S) 图片作为封面候选，当前不自动生成该站正文图集。
- 保存 RSS 作者、发布者、分类、原文链接、GUID、摘要和原始发布时间，来源追踪仍保留转载引用关系，不把 RSS 作者自动认作被引用消息的原始记者。
- 仅请求一页国米 RSS，无详情页请求；`fetch.include_detail: false` 时只读元数据和摘要。Feed 内正文缺失时保留摘要，需在影子运行中观察完整性。
- 普通运行按既有调度执行，本次没有新增定时任务。HTTP 基座保留限速、超时、重试与 SSRF 防护。

## 合规与使用边界

- robots：<https://football-italia.net/robots.txt>，`User-agent: *` 下 `Allow: /`，禁止 wp-admin、wp-login、xmlrpc、trackback 等路径；国米 RSS 未被路径规则禁止。
- robots 同时以 `License` 注释及 `tdl` 引用 <https://m4ow.uk/socw/2.txt>。路径可访问不代表流水线所需的处理与再利用已经获准。
- 所引条款第 4.5 节限制非搜索索引用途的系统性或定期下载，并限制修改、发布和衍生使用；第 7 节限制未经书面授权、与搜索索引无关的抓取、摄取和使用。本站适用于本项目的独立授权尚未取得或确认。
- 猜测的 `/terms-and-conditions/` 返回 404，未将该地址作为有效条款来源；使用上方 robots 实际引用的许可记录核查结论。
- 站方书面许可：尚未取得或确认；公开 RSS、非商用和署名不在本档案中记作站方授权。
- 用户接入决定（2026-12-12）：用户说明“只作为新闻发布，并不商用，且新闻中也注明了来源”，并明确要求“直接接入”。按这一人工指令启用，保留上述条款核查，不把用户决定描述为站方许可。
- 允许范围的站方确认与联系记录：暂无；本文不对版权或许可适用性作法律结论。

## 启用结论

**Enabled / 技术验证通过，用户明确决定接入**。首次核查的停用结论由后续用户指令变更，站方许可状态不变。角色为 `reporting/discovery`，`publisher_confidence: 0.60` 作为与现有媒体源相同的初始限定评分，不是经 Outcome 校准的可靠度，也不构成官方确认或新增独立 Origin；冲突与主体范围守卫继续生效。默认仅进入既有公众号草稿工作流，正式发布仍须人工操作。
