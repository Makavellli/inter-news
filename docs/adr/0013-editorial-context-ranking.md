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

2026-10-10 人工控制契约补充：层级类 pin/boost/demote 与 change_module 分别取最新有效动作；hide 按有效期生效；新增 reset 作为该 Story/club/date 的审计截止点，此前动作退出计算但不删除。Web 的 change-module 统一转为 change_module；正常层级可提升，HOLD 不受 pin/boost/demote 绕过。UI 读取所选日期的计算记录，展示分项贡献和强规则，显式重算后再以固定输入快照/独立版本生成调整稿。pin 只调整层级，不是强制第一个位置；最终头条/模块/时间与叙事顺序由 compose 决定，拖拽位置契约尚未实现。无 Schema 迁移。

- 已实现：迁移 `0014` 新增 `story_classifications/editorial_contexts/rank_decisions/review_actions`；`config/classification.yaml`（类别/球队范围）、`config/contexts.yaml`（可叠加 Context 与信号）、`config/ranking.yaml`（层级/分项权重/强规则）；`club-news classify/context/rank/review` 命令。
- `compose` 在存在排序时按内容模块编排（头条取符合配置的全局最高层条目；当前最低置信度0.90且须直接关联俱乐部），空模块不输出；无排序时保留旧 headline/news/brief 兼容路径。
- 验收：转会密度触发 `transfer_window`、比赛密度触发 `matchday/post_match`；官方转会命中 P0 强规则；低可信传闻不得进入头条；人工 hide/pin/change_module 形成可审计记录并参与重排；每个 RankDecision 保存分项、权重、强规则命中与规则版本。
- 初始权重只作为待批准配置，不得被描述为客观概率；依赖 ADR-0012 的 EditionSpec 和 Artifact 契约。

## 2026-10-30 内容一致性契约

本次实际采集输入、媒体限定评分、保守聚类、Profile全栏目校验、逐条选择审计及续跑/草稿版本绑定见[ADR-0021](0021-content-selection-consistency.md)。Schema未迁移；旧Edition和已上传草稿保留。
