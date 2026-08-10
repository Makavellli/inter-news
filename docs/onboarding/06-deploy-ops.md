# 部署与运维

## 当前本地运行

```powershell
uv sync --dev
uv run club-news config validate
uv run club-news db upgrade
uv run club-news db status
uv run pytest
```

当前 CLI 提供配置校验/查看与数据库迁移/状态能力，不采集新闻或生成日报。

## 当前 CI

GitHub Actions 在 Python 3.12/3.13 上运行 Ruff、格式检查、mypy、pytest 和覆盖率。Dependabot 每周检查 uv 与 Actions 依赖。

## 目标运行方式

- 验证期：手工 CLI 或桌面 Scheduled task。
- 稳定本机：系统任务计划/cron 调用同一 CLI。
- 后续服务器：容器或 CI 调度，需单独 ADR。

## 运维基线（后续实现）

- Job/Stage/Source 结构化状态与失败分类；
- Source health、延迟、采集量；
- 配置/数据库备份与恢复演练；
- 日志、原文缓存、日报和图片的保留期限；
- LLM 用量/成本或 Codex 配额观测。
