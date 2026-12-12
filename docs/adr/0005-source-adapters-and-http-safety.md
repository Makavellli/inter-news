# ADR-0005：Source Adapter SPI 与安全 HTTP 基座

- 状态：Accepted
- 日期：2026-08-10

## 背景

新闻采集需要支持 RSS、网页、API 等不同协议，同时必须防止把站点内容当作可信输入，也不能因为单个信源故障拖垮整批采集。

## 决策

- 定义 `SourceAdapter` SPI 与 `SourceRegistry`；适配器只负责把外部协议转换为统一 `NewsItem`，不决定是否发布。
- `HttpClient` 统一处理超时、重试（429/5xx/网络错误）、退避、限速、响应体大小限制与 SSRF 防护。
- 每个 HTTP 响应保留 `RetrievedArtifact` 证据：URL、状态码、content-type、headers、body hash 与预览；不默认保存完整响应体。
- 采集器对每个信源独立记录 `SourceRun`，单源失败不影响其他源；全部失败才标记 Job 失败。
- `NewsItem` 以 `(source_id, external_id)` 幂等写入，重复采集不会产生重复记录。

## 后果

- 优点：协议变化隔离在适配器内；失败可定位；证据可审计；离线测试通过注入 transport 完成。
- 代价：适配器需要随站点结构变化维护；当前 `InterOfficialSourceAdapter` 绑定 `/en/news` 页面结构，站点改版时需要结构版本告警。

## 2026-12-12 可选栏目空值处理

官网列表中的 `page.nowTrending.articlesCollection.items` 是补充候选入口；任一级缺失或为 null 时视为无补充候选，不得阻止主列表的采集与详情验证。此修复不改变日期窗口、幂等身份及采集状态契约，无数据库迁移。Football Italia 的技术与许可检查见 [信源 Dossier](../dossiers/football_italia.md)，保持待核查且停用。
