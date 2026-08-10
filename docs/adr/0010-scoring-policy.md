# ADR-0010：Confidence/Importance 评分与编辑策略

- 状态：Accepted
- 日期：2026-08-10

## 决策

- Confidence 只反映证据强度（official/two_independent/single/unknown/conflict），Importance 只反映编辑价值（按类别加权）。
- 评分结果写入 `story_decisions`，包含分项、解释与规则版本。
- 单来源高价值内容可进入简讯/新闻，但必须带来源限定词；低置信一律 hold。

## 后果

- 优点：决策可解释、可回放；不会因热度高而放行低可信内容。
- 代价：权重与阈值需用人工 Gold Set 校准后才可用于发布。
