# 项目总览

## 一句话说明

Inter News 是一套“配置驱动、来源可追溯、先事实后写稿”的足球俱乐部新闻生产流水线，首个样板为国际米兰。

## 当前阶段

### 已确认

- 已完成 V0、Phase 1 Foundation、Phase 2 Sources 与 Phase 3 Normalize + Dedupe；证据：`src/club_news/sources/`、`src/club_news/pipeline/`、`migrations/versions/0002_news_items.py`、`docs/dossiers/`、`ROADMAP.md`。
- 已启用 Inter Official 与 FCInterNews 两个信源，真实冒烟采集 24 条并落库。
- 尚未实现去重聚类、来源追踪、AI、日报和调度。

## 系统边界

本项目负责：采集适配、标准化、去重、来源追踪、Story、Fact、评分、日报结构、渲染与运行记录。

本项目当前不负责：Web 后台、用户系统、自动社交发布、分布式平台和绕过任何站点限制。

## 模块地图

| 模块 | 目标职责 | 当前状态 |
| --- | --- | --- |
| `config` | 类型化配置与版本迁移 | 已实现 Phase 1 |
| `domain` | 领域对象与纯策略 | NewsItem 已实现 |
| `sources` | 外部信源适配 | 已实现 RSS/Inter/FCInterNews |
| `extraction` | 正文/元数据/出处线索 | URL/时间/文本规范化已实现 |
| `pipeline` | 阶段编排 | collect/normalize/dedupe 已实现 |
| `storage` | 迁移和 Repository | 运行表 + 新闻/证据/去重候选表已实现 |
| `ai` | 结构化 AI Provider | 空边界 |
| `render` | JSON/Markdown/HTML/卡片 | 空边界 |
| `jobs` | 锁、重跑、状态与失败策略 | Job/SourceRun 记录已实现 |

## 阅读顺序

1. `docs/requirements-review.md`
2. `docs/architecture.md`
3. `ROADMAP.md`
4. `docs/dossiers/`
5. 本目录 01～08
