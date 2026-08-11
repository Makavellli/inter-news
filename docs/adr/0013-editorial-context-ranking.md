# ADR-0013：Editorial Context、模块化编排与多维排序

- 状态：Accepted（Phase 13 已实现，2026-08-11）
- 日期：2026-08-11

## 背景

当前 Importance 主要由静态类别权重决定，无法表达转会窗口、赛前、比赛日、赛后、国家队窗口和大赛等动态关注情境。把来源可信度、当前热度和编辑优先级混为一个总分，会导致低可信热门传闻被放大，或者高价值但单来源的内容被错误隐藏。

## 决策

- 保持 `confidence`、`content_priority` 与 `transfer_probability` 三个概念独立。
- Editorial Context 使用可叠加的权重集合，不使用互斥枚举或硬编码年份。
- 内容先经过发布资格与强规则，再进入 P0/P1/P2/P3/HOLD 层级，最后在层级内按可解释分项排序。
- 报道被分配到可配置 ContentModule；空模块不输出，不生成填充内容。
- 一线队、预备队/Primavera、青训、女足等使用可配置 `team_scope`；女足不默认归入青年层级。
- 人工置顶、降权、隐藏和改模块必须形成审计记录，不能无痕覆盖机器结果。

## 后果

- 优点：不同时间的新闻稿更符合球迷关注；排序可解释；热度不会改变事实可信度。
- 代价：需要赛历、分类、Context 和人工标注数据；权重必须通过影子运行校准。
- 风险：Context 信号不足时可能过拟合少量规则，因此必须保留 `regular_day` 降级和人工覆盖。

## 实施边界与验收

- 已实现：迁移 `0014` 新增 `story_classifications/editorial_contexts/rank_decisions/review_actions`；`config/classification.yaml`（类别/球队范围）、`config/contexts.yaml`（可叠加 Context 与信号）、`config/ranking.yaml`（层级/分项权重/强规则）；`club-news classify/context/rank/review` 命令。
- `compose` 在存在排序时按内容模块编排（头条取全局最高层且置信度 >= 0.5 的条目），空模块不输出；无排序时保留旧 headline/news/brief 兼容路径。
- 验收：转会密度触发 `transfer_window`、比赛密度触发 `matchday/post_match`；官方转会命中 P0 强规则；低可信传闻不得进入头条；人工 hide/pin/change_module 形成可审计记录并参与重排；每个 RankDecision 保存分项、权重、强规则命中与规则版本。
- 初始权重只作为待批准配置，不得被描述为客观概率；依赖 ADR-0012 的 EditionSpec 和 Artifact 契约。
