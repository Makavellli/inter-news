# ADR-0007：来源追踪（Provenance）

- 状态：Accepted
- 日期：2026-08-10

## 决策

- 以 `provenance_edges` 记录 publisher、origin、reporter 关系，并保留规则方法、置信度与证据片段。
- 原始来源未知时显式写 `method=unknown`，不猜测。
- 转载链通过 reporter 字典与规则解析；`Story` 评分只统计独立 reporter 数量。

## 后果

- 优点：可追溯“转载同一记者 ≠ 多方证实”；未知来源可见可审计。
- 代价：规则解析覆盖有限，复杂引述需 Phase 6 AI Provider 增强。
