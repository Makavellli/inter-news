# ADR-0008：Story 聚类与生命周期

- 状态：Accepted
- 日期：2026-08-10

## 决策

- 以 `stories` + `story_members` 表示现实事件聚合；`Duplicate`（同一篇文章）与 `Story`（同一事件）分离。
- 聚类先按 canonical URL / body hash 精确归组，再按标题相似度（RapidFuzz + 共享词元阈值）合并。
- 生命周期状态：new → active/official/stale；官方源成员自动升级为 official。
- 聚类与生命周期按版本化规则重算，结果可审计、可回放。

## 后果

- 优点：不同报道不误删，同一事件可聚合；`Daily Delta` 依赖 Story 成员变化。
- 代价：模糊聚类阈值需用标注集校准；AI 复核作为后续增强点。
