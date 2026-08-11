# 变更日志

## Unreleased（2026-08-11，文档规划）

- 新增 `docs/design/modular-editorial-platform.md`：详细设计 Stage Artifact、EditionSpec、多 Profile/模板、Context、模块、动态排序、转会 Claim/Outcome、可靠度、Discovery、比赛/国家队数据、音视频、审核与发布。
- 新增 Proposed ADR-0012～0015，明确阶段契约、情境排序、转会可靠度和信源发现审批边界。
- 将 `ROADMAP.md` 的 V1/V2 拆为 Phase 11～17，逐阶段列出前置决策、节点任务、表/配置影响和退出条件。
- 重写 `docs/EVOLUTION_PLAN.md`，调整为“先内容契约与多模板，再情境/情报，最后渠道生产”。
- 同步架构、需求审核、运行手册、评测/Source Dossier 模板、README、AGENTS 和 onboarding；修复迁移版本、edit 阶段及 V0/未实现等过期表述。
- 本节仅记录文档与规划变更；没有实现 Phase 11+ 代码、表、配置或命令。

## 0.3.0（2026-08-10/11）

- 新增采集进度：`progress.json` 实时写入 + `club-news progress` 查看。
- 新增公众号/视频演进计划：`docs/EVOLUTION_PLAN.md`。
- 新增业务流程图与数据流程图：`docs/architecture.md`。
- 日报输出改为国际米兰黑蓝主题。
- 业务代码补充简洁中文注释。
- 新增 edit 中文编辑/润色环节, 日报补充正文与附加信息(迁移 0011)。
- 中文润色支持多后端: Mock / Codex CLI / OpenAI 兼容 API(DeepSeek/Kimi)。
- 接入 DeepSeek 中文润色（deepseek-v4-flash）并启用完整翻译。
- Phase 11 MVP：StageArtifact DAG 与 EditionSpec（compose/render），分支 codex/docs-modular-editorial-plan。
- Phase 4～10 功能交付：来源追踪、Story、Fact、评分、日报、卡片、编排、评测。

## 0.2.0（2026-08-10）

- Phase 3：版本化规范化、内容 hash、精确去重候选。

## 0.1.0（2026-08-10）

- Phase 1/2：配置、SQLite 迁移、采集框架与 Inter/FCInterNews 适配器。

## 0.0.0（2026-08-10）

- V0：工程初始化、文档与 CI。
