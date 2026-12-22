# 架构决策记录（ADR）

| ADR | 状态 | 决策 |
| --- | --- | --- |
| [0001](0001-modular-monolith.md) | Accepted | 模块化单体与端口/适配器边界 |
| [0002](0002-config-source-of-truth.md) | Accepted | YAML 是静态配置唯一事实源 |
| [0003](0003-ai-and-scheduling-boundaries.md) | Accepted | AI Provider 与调度器均为可替换外部适配器 |
| [0004](0004-sqlite-and-migrations.md) | Accepted | SQLite + Alembic 作为运行存储 |
| [0005](0005-source-adapters-and-http-safety.md) | Accepted | Source Adapter SPI 与安全 HTTP 基座 |
| [0006](0006-normalization-and-dedup-candidates.md) | Accepted | 版本化规范化与精确去重候选 |
| [0007](0007-provenance.md) | Accepted | 来源追踪（Publisher/Origin/Reporter） |
| [0008](0008-story-clustering.md) | Accepted | Story 聚类与生命周期 |
| [0009](0009-fact-ledger.md) | Accepted | Fact Ledger 与 AI Provider 边界 |
| [0010](0010-scoring-policy.md) | Accepted | Confidence/Importance 评分与编辑策略 |
| [0011](0011-reports-and-orchestration.md) | Accepted | 日报、渲染与流水线编排 |
| [0012](0012-stage-artifacts-edition-spec.md) | Accepted | 版本化阶段 Artifact、EditionSpec 与多渲染 |
| [0013](0013-editorial-context-ranking.md) | Accepted | Editorial Context、模块化编排与多维排序（Phase 13） |
| [0014](0014-transfer-claims-reliability.md) | Accepted | Transfer Claim、Outcome、可靠度与概率边界（Phase 14） |
| [0015](0015-source-discovery-approval.md) | Accepted | 自动发现只提名候选，人工批准后才能启用（Phase 15） |
| [0016](0016-editorial-profile-prompt-template.md) | Accepted | EditionProfile、Prompt 与渲染模板注册表（Phase 12） |
| [0017](0017-local-web-management-console.md) | Accepted | 本地 Web 管理控制台、持久化操作队列与审计（0.11.0） |
| [0018](0018-wechat-draft-integration.md) | Accepted | 微信公众号草稿箱对接：草稿不自动发布、密钥走环境变量、幂等发布记录（Phase 17 受控切片） |
| [0019](0019-llm-assisted-calibration.md) | Accepted | LLM 辅助编辑策略校准：提案-校验-人工批准，不自动改权重（0.11.0+） |
| [0020](0020-wechat-freepublish.md) | Accepted | 公众号正式图文发布：人工触发 + `publish_mode` 闸门，复用 `publication_records` 审计；不等同订阅者消息群发 |

`Accepted` 表示当前实现应遵守的决策；`Proposed` 仅表示后续阶段的设计候选，必须在对应 Phase 开始前确认，不能据此声称功能已实现。当前 ADR-0001～0027 均为 Accepted，0024 的范围为 P0 本地试验。

- [ADR-0021：采集输入、组稿覆盖与草稿版本一致性](0021-content-selection-consistency.md)
- [ADR-0022：以俱乐部为主体的准入与正文图集保留](0022-club-scope-and-body-media.md)
- [ADR-0023：同源文章更新的不可变修订与正文时间窗](0023-source-content-revisions.md)
- [ADR-0024：赛前分析独立触发与本地试稿（已取消后续开发）](0024-prematch-local-pilot.md)
- [ADR-0025：跨期事件选稿与评论署名](0025-event-coverage-and-byline.md)
- [ADR-0026 公众号定稿审稿与模型任务分配](0026-wechat-draft-review.md)
- [ADR-0027 草稿自动恢复、远端对账验收及备用审稿](0027-wechat-delivery-recovery.md)
- [ADR-0028 蓝黑往事的本地生产与审核](0028-nerazzurri-stories.md)
- [ADR-0029 整期去重与审稿纠错记录](0029-editorial-recurrence.md)
- [ADR-0030 公众号审稿按批续接](0030-review-batch-recovery.md)
- [ADR-0031 拒绝重复替换并保留原问题](0031-repeated-copyedit.md)
- [ADR-0032 草稿优先与多模型接手](0032-draft-first.md)
