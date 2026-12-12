# Source Dossier：Inter Official Website

## 基本信息

- Source ID：`inter_official_news`
- 名称：Inter Official Website（News）
- 拥有方：FC Internazionale Milano
- 首页：<https://www.inter.it/en/news>
- 类型：webpage（Next.js 服务端渲染，无需浏览器）
- 验证日期：2026-08-10
- 验证方式：HTTP 直连 + `__NEXT_DATA__` 结构解析

## 合规与使用边界

- robots.txt：`User-agent: *`，`Disallow:`（全部允许）；Sitemap：<https://www.inter.it/sitemap.xml>。
- 站点正式 ToS 页面：待确认（首次产品化前必须记录）。
- 个人研究用途：解析元数据、标题、日期与 `totalText` 摘要；不在未经授权的情况下重新发布官方图片（Bynder 资产）。
- 全文留存：默认只保存必要正文快照用于事实账本，对外发布仍以摘要+链接为主。

## 技术验证

- 列表入口：`GET https://www.inter.it/en/news`，响应约 700KB HTML；解析 `__NEXT_DATA__` 中 `pageProps.newsCarousel`、`pageProps.moreNews`（以及 `pageProps.page.nowTrending`）。
- 列表字段：`title`、`slug`、`date`（ISO 8601 带 +02:00 偏移）、`sys.id`（Contentful 稳定 ID）、`categoriesCollection.items[].title/slug`、`headerImage[].src`、`accessLevel`、`pageType`（article/gallery）。
- 详情入口：`GET https://www.inter.it/en/news/{slug}`；解析 `pageProps.page`：`title`、`date`、`sys.id/firstPublishedAt/publishedAt`、`totalText`（正文全文）、`categoriesCollection`。
- 分页：静态页面未暴露全部文章的分页参数（待确认：Contentful/GraphQL 端点）；MVP 采用单页 + 高频重复运行补漏，影子运行期验证召回。
- 时间：ISO 8601 + 时区偏移；`sys.firstPublishedAt` 为 UTC；解析失败必须保留原始文本，不得伪造。
- 稳定 ID：`sys.id`（如 `2cgDvNWlwTE1t4RusgDKqW`）。
- 建议频率：`interval_minutes: 30`；限速 ≤1 req/s；timeout 20s；重试 2 次（429/5xx/网络错误）。
- 失败样本：需要补充（网络中断、HTML 结构变更、日期缺失）。

## 质量与风险

- 角色：`authority`、`primary`；MVP 视为权威必需源（发布门槛候选）。
- 风险：页面结构变更会导致解析失败，必须有结构版本与告警；正文仅英文版 `en/news`，中文翻译在后续阶段处理。
- 启用结论：Enabled（列表 + 详情）。

## 2026-12-12 故障修复

- 官网 HTTP 200，但列表数据的 `page.nowTrending` 返回 null；原采集器对空值调用 `.get()`，在处理正常新闻候选前中断。
- `page`、`nowTrending`、`articlesCollection` 和 `items` 缺失或为 null 时按空栏目处理，继续采集 `newsCarousel` 与 `moreNews`，保留原日期过滤和详情提取。
- 离线回归覆盖各级可选字段为空的列表，检查新闻、详情正文、分类、身份及请求证据均保留。历史失败记录不改写，健康快照仍按窗口内成功/失败次数统计。
