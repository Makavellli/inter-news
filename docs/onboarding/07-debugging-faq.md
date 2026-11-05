# 排障 FAQ

## 安装失败

1. 确认 `python --version` 为 3.12 或 3.13。
2. 确认 `uv --version` 可用。
3. 删除失败创建的 `.venv` 后重新 `uv sync --dev`（只删除仓库内明确的 `.venv`）。
4. 检查 `uv.lock` 和 `pyproject.toml` 是否来自同一提交。

## CI 与本地不一致

- 先执行 `uv sync --locked --dev`；
- 使用 CI 相同 Python 版本；
- 分别运行 Ruff、mypy、pytest，定位具体门禁；
- 检查行尾是否被 `.gitattributes` 统一为 LF。

## 复制项目后测试跑到旧目录

Windows `.venv/Scripts` 启动器可能保存旧绝对路径，`uv sync --dev` 仅重装项目本身不足以修复所有启动器。先停止使用该虚拟环境的测试/服务，再运行 `uv sync --dev --reinstall`（保持 `uv.lock` 版本）。用 `uv run python -c "import sys,club_news; print(sys.executable); print(club_news.__file__)"` 核对当前目录，再运行质量门禁；诊断时可用 `uv run python -m pytest` 绕过旧 pytest 启动器。

## 某信源无数据

按 SourceRun → HTTP 状态 → 响应类型/大小 → list 解析 → detail 解析 → 时间过滤 → 去重顺序排查，不能直接扩大时间窗掩盖问题。

## 消息被判为多方证实

检查 ProvenanceEdge 和独立 origin 集合。多个 publisher 都引用同一记者时，独立来源应为 1。

## 日报事实错误

沿 DailyReport item → StoryDecision → Fact → Evidence → NewsItem → 原始 URL 回溯，同时记录规则、Prompt、配置和代码版本。

## Edition/模板内容不一致（Phase 11/12 已实现）

先比较 EditionSpec 的 content hash 和 Story/Fact/Source 引用：若 Edition 一致但输出不同，检查 Template/Renderer 版本；若 Edition 已不同，检查输入 Artifact、Profile、Context 和 RankDecision。普通 Renderer 不回查数据库补事实；公众号路径目前会查 StoryMember/NewsItem 补图片与元信息，需额外检查 Story 重建及成员关联。详见 [运行机制与调整指南](09-system-operation-and-adjustment-guide.md)。

## 转会可靠度异常（Phase 15 已实现）

沿 ReliabilitySnapshot → ClaimOutcome → TransferClaim → origin Evidence 回溯。重点检查转载是否重复计数，以及 `aborted_external/changed_after_report/expired_unknown` 是否被错误当成 `refuted`。
