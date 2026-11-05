# 部署与运维

## 当前本地运行

```powershell
uv sync --dev
uv run club-news config validate
uv run club-news db upgrade
uv run club-news source list
uv run club-news source test fcinternews --since-hours 12
uv run club-news collect --club inter --since-hours 12
uv run club-news normalize --club inter
uv run club-news dedupe --club inter
uv run club-news provenance --club inter
uv run club-news stories --club inter
uv run club-news facts --club inter
uv run club-news score --club inter
uv run club-news edit --club inter
uv run club-news report --club inter
uv run club-news run --club inter
uv run club-news evaluate --club inter --gold <gold.json>
uv run club-news quality --club inter
uv run club-news locks
uv run club-news db status
uv run pytest
```

本地控制台需额外安装 Node.js 20.19+ 并构建前端：

```powershell
Set-Location web
npm install
npm run build
Set-Location ..
uv run club-news web
```

默认仅监听 `http://127.0.0.1:8765`；不得通过修改 host 检查直接改成远程后台。

- `collect`：采集并写入 `news_items` / `retrieved_artifacts`。
- `normalize`：重算 URL/正文规范化与 `body_hash`（按规则版本幂等）。
- `dedupe`：生成精确去重候选（只标记，不合并）。
- `run`：完整流水线；`evaluate/quality`：影子运行评测；`locks`：查看活动锁。
- `source test` 只验证采集不落库。
- `run --dry-run` 回滚数据库、隔离产物到 `outputs/dry-run/<run-id>/` 并跳过微信请求；仍执行采集 HTTP 与 LLM。公众号本地预览用 `wechat preview`。

## 当前 CI

GitHub Actions 在 Python 3.12/3.13 上运行 Ruff、格式检查、mypy、pytest 和覆盖率；测试默认完全离线。

## 目标运行方式

- 验证期：手工 CLI 或桌面 Scheduled task。
- 稳定本机：系统任务计划/cron 调用同一 CLI。
- 后续服务器：容器或 CI 调度，需单独 ADR。

## 仍待补齐的运维规划

- 配置/数据库备份与恢复演练；
- 日志、原文缓存、日报和图片的保留期限；
- LLM 用量/成本或 Codex 配额观测。

Source health、延迟、采集量、去重候选和失败摘要已可从 CLI/本地控制台查看；required Source/DEGRADED 状态传播仍未收口。

Phase 11～16 已实现 Artifact 保留/清理、Edition/Render 状态、模板版本、信源候选/健康度/可靠度、比赛/国脚数据（`compose/render/snapshots/rank/review/transfer/discovery/health/reliability/match` 等命令可用）；公众号真实草稿上传/回读/复推已通过，手机复核与真实正式发布尚未验收；Phase 17 后续还将扩展其他渠道、更正和撤回审计，规划命令不得按当前命令运行，详见 `docs/design/modular-editorial-platform.md`。
