# ADR-0011：日报、渲染与流水线编排

- 状态：Accepted
- 日期：2026-08-10

## 决策

- `daily_reports` 保存结构化日报 JSON；Markdown/HTML/卡片是确定性渲染，空栏目不输出。
- `run` 命令当前按 collect→normalize→dedupe→provenance→stories→facts→score→classify→context→rank→edit→report→cards→wechat 顺序执行，受 `job_locks` 保护，支持 `--resume-from` 与 `--dry-run`。
- 执行报告 `execution-report.json` 记录每个 stage 的耗时与错误。
- 卡片先渲染 HTML（1080×1440 样式）；PNG 依赖可选 Playwright，不进入 CI。

## 后果

- 优点：一次命令完成每日生产，失败可定位可重放；渲染与数据分离。
- 代价：单一流水线耦合较高，阶段拆分需要额外 ADR。

## 后续演进

ADR-0012 已在 Phase 11 落地，将内容编排与渲染拆为 `EditionSpec → RenderArtifact`，并增加版本化阶段 Artifact。当前仍保留本 ADR 的 DailyReport v1 作为兼容模型；新内容版本与多模板能力以 ADR-0012/0016 为准。

## 2026-10-30 内容一致性契约

本次实际采集输入、媒体限定评分、保守聚类、Profile全栏目校验、逐条选择审计及续跑/草稿版本绑定见[ADR-0021](0021-content-selection-consistency.md)。Schema未迁移；旧Edition和已上传草稿保留。
