# 项目总览

## 一句话说明

Inter News 是一套“配置驱动、来源可追溯、先事实后写稿”的足球俱乐部新闻生产流水线，首个样板为国际米兰。

最新完整导读：[运行机制与调整指南](09-system-operation-and-adjustment-guide.md)；代码定位：[CodeGraph 图谱](../codegraph/README.md)（2026-10-04）。

## 当前阶段

### 已确认

- 已完成 Phase 1～16、A/B 实验、0.11.0 本地管理控制台与微信公众号草稿箱对接，Phase 10 评测工具已就绪；证据：`src/club_news/`、`web/`、`migrations/versions/0001..0020`、`docs/operations/runbook.md`、`ROADMAP.md`。
- 已启用 Inter Official 与 FCInterNews 两个信源；2026-08-10 首次冒烟 24 条。2026-10-03 默认数据库核查有 267 条 NewsItem、20 个 Edition，无成功推送记录；当前任务见 `docs/project-status.md`。
- 公众号真实账号上传/回读/复推已通过，联调使用独立数据库，未回写上面的默认库历史快照。手机样式复核与真实正式发布尚未验收；7～14 天影子运行、Phase 17 其余渠道和多俱乐部仍待执行。

## 系统边界

本项目负责：采集适配、标准化、去重、来源追踪、Story、Fact、评分、分类/Context/排序、Edition 与渲染、转会/信源/比赛数据、流水线编排、质量实验及本地管理控制台。

本项目当前不负责：远程多用户后台、真实认证、自动社交发布、音视频生产、分布式平台和绕过任何站点限制。本地回环管理控制台已实现。

## 模块地图

| 模块 | 目标职责 | 当前状态 |
| --- | --- | --- |
| `config` | 类型化配置与版本迁移 | 已实现（18 份 YAML；`polish.zh.v1`/`calibration.propose.v1` 已注册） |
| `domain` | 领域对象与纯策略 | Phase 1～16 领域对象已实现 |
| `sources` | 外部信源适配 | 已实现 RSS/Inter/FCInterNews |
| `extraction` | 正文/元数据/出处线索 | URL/时间/文本规范化已实现 |
| `pipeline` | 阶段编排 | `run` 14 节点及 compose/render/transfer/discovery/match/experiment/wechat/calibrate 已实现 |
| `storage` | 迁移和 Repository | 45 张运行/业务/质量/控制台表已实现（0001～0020） |
| `ai` | 结构化 AI Provider | Mock/Codex/OpenAI 兼容中文润色后端已实现；事实抽取的真实 Provider 仍待评测 |
| `render` | JSON/Markdown/HTML/卡片 | 已实现 |
| `jobs` | 锁、重跑、状态与失败策略 | 已实现（job_locks + runner） |
| `web` | 本地 API、操作队列、能力/节点注册与 SPA 托管 | 已实现（仅回环访问） |
| `web/` | React/TypeScript/Vite 前端 | 已实现；`dist` 为本地构建产物 |

## 阅读顺序

1. `docs/requirements-review.md`
2. `docs/architecture.md`
3. `ROADMAP.md`
4. `docs/design/modular-editorial-platform.md`（Phase 11/12/13/14/15/16 已实现，Phase 17 规划）
5. `docs/system-parameters.md`（参数在哪里、如何更新、固定/动态、自我进化方向）
6. `docs/web-console.md`（本地控制台启动、API 与安全边界）
7. `docs/operations/runbook.md`
8. `docs/dossiers/`
9. 本目录 01～08
