# Source Dossier：FCInterNews

## 基本信息

- Source ID：`fcinternews`
- 名称：FC Inter News
- 拥有方：FCInterNews 编辑部
- 首页：<https://www.fcinternews.it/>
- 类型：rss（列表）+ webpage（详情）
- Feed：<https://www.fcinternews.it/rss/>
- 验证日期：2026-08-10
- 验证方式：HTTP 直连；RSS 200 `application/rss+xml`，详情页服务端渲染

## 合规与使用边界

- robots.txt：允许 `*`；禁止 `/admin`、`/ext`、`/pixel`、`/partite`、`/partidos`、`/calendario_classifica`、`/*start=*`（因此不使用 start 分页参数）。
- 许可：会话记录中编辑说明“个人使用免费，商业使用需联系编辑部”；正式条款页待确认。当前按个人/内部研究用途启用。
- 全文留存：Feed 只提供摘要；详情页正文仅在个人研究用途内保存必要快照，对外发布引用原文链接。

## 技术验证

- Feed 入口：`GET https://www.fcinternews.it/rss/` → 200 `application/rss+xml; charset=UTF-8`，约 18KB、约 20 条。
- Feed 字段：`guid`（稳定 `idnotizia`）、`pubDate`（RFC 822 带 +0200）、`title`、`link`（文章 URL）、`description`（摘要）、`category`、`enclosure.url`（图片）。
- 详情入口：`GET <item.link>`；正文位于 `div.col-12.text span p`（页首有一个全站比分组件 `<p>`，需过滤或限定容器）；页面未提供 `article:published_time` meta，发布时间以 Feed `pubDate` 为准。
- 分页：Feed 当前为最新一页；robots 禁止 `start` 参数，不实现分页抓取。
- 时间：`pubDate` RFC 822 + 时区；解析失败保留原始文本。
- 稳定 ID：`guid`（如 `https://www.fcinternews.it/?action=read&idnotizia=1015672`）。
- 建议频率：`interval_minutes: 30`；限速 ≤1 req/s；timeout 20s；重试 2 次。
- 失败样本：需要补充（空 Feed、编码异常、详情页结构变化）。

## 质量与风险

- 角色：`reporting`、`discovery`；不得把 FCInterNews 自动当作第一手来源，须保留原文对 Romano/Moretto/Sky/ANSA 的引用关系（Phase 4）。
- 风险：站内比分组件混入正文；Feed 字段可能变更；商业使用许可未确认。
- 启用结论：Enabled（Feed 列表 + 详情正文）。
