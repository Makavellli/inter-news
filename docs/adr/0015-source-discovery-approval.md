# ADR-0015：信源发现只自动提名，不自动启用

- 状态：Accepted（Phase 15 已实现，2026-08-11）
- 日期：2026-08-11

## 背景

现有信源依赖人工配置和 Source Dossier。未来可从文章引用、外链、记者署名和 Web Search 自动发现候选，但自动抓取未知域名会引入 ToS、robots、版权、SSRF、低质量内容和错误信誉等风险。

## 决策

- Discovery 与生产 Source Registry 分离；发现结果只进入 `source_candidates`。
- 候选按 discovered→profiled→dossier_pending→technical_tested→approved→enabled 生命周期推进。
- 只有人工批准 Dossier 后，才能通过 Git 变更将 SourceConfig 设为 enabled。
- 候选评价基于可审计指标：原创 Claim、引用关系、时效、解析健康度、转载率与合规状态；LLM 主观判断不能单独批准信源。
- 社交帖子、赛程记录、转录和媒体资产作为类型化 Evidence 接入，并分别保存原始 URL/ID、许可和解析版本。
- 新增真实信源继续遵守 ADR-0005 的 HTTP 安全和失败隔离边界。

## 后果

- 优点：可以扩大覆盖面而不绕过合规；候选质量和批准过程可审计。
- 代价：自动发现不会立即提升采集量，需要人工审查和适配器开发。
- 风险：候选积压会产生噪声，Phase 15 必须定义去重、过期和归档策略。

## 实施边界

本 ADR 不批准任何当前 pending 信源启用，也不授权真实 Web Search。每个具体 Source 仍需独立 Dossier、测试、验证日期和失败策略。


## 实施边界与验收

- 已实现：迁移 `0016` 新增 `source_candidates/source_candidate_evidence/source_health_snapshots/reliability_snapshots`；`config/reliability.yaml`（先验/窗口/最小样本/Outcome 权重）；`club-news discovery scan|list|add|approve`、`club-news health`、`club-news reliability` 命令。
- 自动发现只产生候选（`discovered`），任何代码路径都不创建 enabled 生产信源；审批必须先录入 Dossier 证据（ToS/robots/版权），批准后仍需 Git 变更 `sources.yaml` 才启用。
- 可靠度按 (subject × topic × claim_type × window) 用带先验 Beta 更新；`aborted_external/changed_after_report/expired_unknown/superseded` 不进入样本；展示样本量、Wilson 区间与漂移，样本不足显示 insufficient。
- 抓取健康度（成功率/延迟/连续失败/新鲜度）与内容可靠度分表存储，互不混淆。
