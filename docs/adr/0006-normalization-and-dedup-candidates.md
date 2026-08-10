# ADR-0006：版本化规范化与精确去重候选

- 状态：Accepted
- 日期：2026-08-10

## 背景

去重需要区分“同一篇文章”（Duplicate）与“同一事件”（Story）。Phase 3 只处理前者，并且只标记候选，不合并、不删除。

## 决策

- 规范化规则（URL 跟踪参数、Unicode、空白）放入 `config/normalization.yaml`，以 `rules_version` 版本化。
- `news_items` 增加 `normalized_title`、`normalized_body`、`body_hash` 与三类规则版本列；重复执行相同版本应幂等。
- 精确去重候选写入 `dedup_candidates`：以 `(left, right, reason, rules_version)` 幂等去重，`reason` 为 `content_hash` 或 `canonical_url`。
- 候选只标记不合并；Story 聚类和人工裁决在后续阶段处理。
- 规范化/去重以独立 CLI 命令执行并记录 Job/StageRun，便于重放和审计。

## 后果

- 优点：规则变更可回放；疑似重复可见可审计；不会误删不同报道。
- 代价：跨源同正文但目前 canonical URL 不同时需要人工确认；`dedup_candidates` 只增不改，长期需归档策略。
