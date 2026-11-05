# 存储与契约

## 当前状态

### 已确认

- 迁移版本：`0020`。
- 运行与采集表：`job_runs`、`stage_runs`、`source_runs`、`news_items`、`retrieved_artifacts`、`job_locks`。
- 语义表：`provenance_edges`、`stories`、`story_members`、`facts`、`fact_evidence`、`story_decisions`、`daily_reports`。
- `stories` 含中文编辑字段：`title_zh/body_zh/edit_status/edited_at`（迁移 0011）。
- 质量表：`quality_evaluations`。
- 去重候选表：`dedup_candidates`（只标记不合并）。
- Phase 11/12 表：`stage_artifacts`、`stage_artifact_inputs`、`input_snapshots`、`edition_runs`、`edition_modules`、`edition_items`、`render_artifacts`。
- Phase 13 表：`story_classifications`、`editorial_contexts`、`rank_decisions`、`review_actions`。
- Phase 14 表：`transfer_cases`、`transfer_claims`、`transfer_claim_evidence`、`transfer_claim_outcomes`、`transfer_probability_snapshots`。
- Phase 15 表：`source_candidates`、`source_candidate_evidence`、`source_health_snapshots`、`reliability_snapshots`。
- Phase 16 表：`fixtures`、`lineups`、`player_appearances`、`squad_memberships`、`national_team_callups`。
- 自我进化表：`experiment_runs`（A/B 权重实验与裁决）。
- 管理控制台表：`operation_requests`、`operation_events`、`audit_events`（持久化操作、SSE 事件与审计）。
- 发布记录表：`publication_records`（迁移 0020，按 (edition_id, channel_id) 幂等记录公众号草稿推送状态/external_id/重试/错误）。
- 时间列统一 UTC；SQLite 通过 `UTCDateTime` 保持时区语义。

## 契约演进原则

- 配置、数据库、Prompt 和 DailyReport 分别版本化；数据库通过 Alembic 迁移演进。
- 规范化/聚类/评分规则均以 `rules_version` 版本化，重复执行遵守各阶段现有幂等约束。
- AI 中文润色后端在 config/ai.yaml 配置（mock/codex/openai_compat），密钥不入库。
- 每个 Job 保存配置 hash；执行报告写入 `outputs/<date>/<club>/execution-report.json`。
- 输入快照（`input_snapshots`）按内容 hash 幂等复用；`compose` 支持 `--as-of/--input-run`，但指定运行需已有快照绑定；冻结候选不等于冻结当前 Rank/Context/Profile，细节见 [运行机制与调整指南](09-system-operation-and-adjustment-guide.md)。

## Phase 17 规划表（部分已落地）

| 阶段 | 表组 | 用途 | 状态 |
| --- | --- | --- | --- |
| 17 | `publication_records` | 公众号草稿审计（草稿箱切片） | 已实现（迁移 0020） |
| 17 | 媒体 Artifact（音视频） | 音频/视频版本与发布 | 规划 |

建议字段、唯一约束和实施顺序见 `docs/design/modular-editorial-platform.md`。草稿箱切片迁移号为 `0020`；其余在实现阶段分配，不因规划文档预留。

## 待确认

- Story 聚类阈值与评分权重需人工 Gold Set 校准。
- 事实抽取的真实 Provider 仍需评测；中文润色已支持 Mock/Codex/OpenAI 兼容后端。
- Artifact 保留期、Edition 兼容迁移和可靠度公开范围待确认。
