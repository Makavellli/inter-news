# 部署与运维

## 当前本地运行

```powershell
uv sync --dev
uv run club-news config validate
uv run club-news db upgrade
uv run club-news source list
uv run club-news source test fcinternews --since-hours 12
uv run club-news collect --club inter --since-hours 12
uv run club-news edit --club inter
uv run club-news normalize --club inter
uv run club-news dedupe --club inter
uv run club-news provenance --club inter
uv run club-news stories --club inter
uv run club-news facts --club inter
uv run club-news score --club inter
uv run club-news report --club inter
uv run club-news run --club inter
uv run club-news evaluate --club inter --gold <gold.json>
uv run club-news quality --club inter
uv run club-news locks
uv run club-news db status
uv run pytest
```

- `collect`：采集并写入 `news_items` / `retrieved_artifacts`。
- `normalize`：重算 URL/正文规范化与 `body_hash`（按规则版本幂等）。
- `dedupe`：生成精确去重候选（只标记，不合并）。
- `run`：完整流水线；`evaluate/quality`：影子运行评测；`locks`：查看活动锁。
- `source test` 只验证采集不落库。
- `run --dry-run` 当前只保证数据库回滚，Renderer 仍可能写预览文件；运行前检查输出目录并避免将其用于发布判断。

## 当前 CI

GitHub Actions 在 Python 3.12/3.13 上运行 Ruff、格式检查、mypy、pytest 和覆盖率；测试默认完全离线。

## 目标运行方式

- 验证期：手工 CLI 或桌面 Scheduled task。
- 稳定本机：系统任务计划/cron 调用同一 CLI。
- 后续服务器：容器或 CI 调度，需单独 ADR。

## 尚未实现的运维规划

- Source health、延迟、采集量、去重候选数、失败分类面板；
- 配置/数据库备份与恢复演练；
- 日志、原文缓存、日报和图片的保留期限；
- LLM 用量/成本或 Codex 配额观测。

Phase 11～16 已实现 Artifact 保留/清理、Edition/Render 状态、模板版本、信源候选/健康度/可靠度、比赛/国脚数据（`compose/render/snapshots/rank/review/transfer/discovery/health/reliability/match` 等命令可用）；Phase 17 还将增加渠道发布、更正和撤回审计，规划命令不得按当前命令运行，详见 `docs/design/modular-editorial-platform.md`。
