# 采集进度功能：可行性分析与实施

## 1. 结论

可行，且成本很低。已实现为“实时进度 JSON + CLI/UI 查看”，并在 `run` 全流水线中接入：每个阶段与每个信源的状态都会原子写入 `outputs/<date>/<club>/progress.json`，供运行期间随时查看。

## 2. 可选方案对比

| 方案 | 优点 | 缺点 | 结论 |
| --- | --- | --- | --- |
| 只依赖数据库 `stage_runs/source_runs` | 已有表，零新增 | 长任务未提交前外部看不到实时状态；Web 查询需额外接口 | 不适合实时展示 |
| 进度 JSON 文件 | 实现简单、跨进程可见、无需网络 | 单文件无历史；只适用于单实例 | 采用 |
| 内存事件 + 日志 | 实现最简单 | 只能看日志，无法结构化消费 | 辅助 |
| 进度服务/SSE/WebSocket | 适合浏览器持续观察 | 需要常驻 Web 进程 | Operation 事件已采用 SSE；runner 进度仍保留 JSON |

## 3. 实施内容

- `src/club_news/jobs/progress.py`：`ProgressTracker`，线程安全、原子写入。
- `run` 集成：阶段开始、信源开始/成功/失败均更新进度。
- CLI：`uv run club-news progress --club inter --date <date>` 实时查看。
- 执行完成后进度文件保留，可作为最后一次运行快照。

## 4. 使用示例

```powershell
uv run club-news run --club inter --date 2026-08-11
# 另一个终端：
uv run club-news progress --club inter --date 2026-08-11
```

## 5. 局限与后续

- 仅支持单实例单任务进度；并发由 `job_locks` 保证。
- 进度文件每次运行覆盖；如需历史，可归档到 `execution-report.json`。
- 本地控制台已通过 `/api/v1/runtime` 读取进度快照，并用 OperationEvent SSE 推送后台操作事件；`ProgressTracker` 与 OperationEvent 仍是两套通道，后续可在不破坏 JSON 兼容的前提下统一。
