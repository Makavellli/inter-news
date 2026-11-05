# 业务领域

## 核心问题

把过去一段时间内分散、重复、转载链复杂且可信程度不同的俱乐部信息，转化为一份人工可审核、事实可追溯的中文日报。

## 核心对象

| 对象 | 含义 | 关键约束 |
| --- | --- | --- |
| Source | 配置的外部信息入口 | 使用前完成可用性与合规验证 |
| RetrievedArtifact | 一次采集得到的原始响应证据 | 不等同于可发布新闻 |
| NewsItem | 标准化后的文章/消息 | 保留 URL、时间、publisher |
| ProvenanceEdge | 发布、转载、引述、原始记者关系 | 转载不得重复计数 |
| Story | 多篇文章描述的同一现实事件 | 与 Duplicate 严格分开 |
| Fact | 可被证据支持或反驳的声明 | 可发布 Fact 必须绑定 Evidence |
| DailyReport | 经选择的结构化日报 | 先 JSON，再渲染格式 |

Phase 11～16 已实现的扩展对象：

| 对象 | 含义 | 关键约束 |
| --- | --- | --- |
| StageArtifact | 某阶段的版本化输入/输出快照 | 保存 Schema、范围、hash 和依赖 |
| EditorialContext | 当天可能重叠的编辑情境 | 由赛历/事件/人工覆盖生成，不硬编码年份 |
| ContentModule | 官宣、转会、比赛、国家队等内容槽位 | 空模块不输出，不为模板填充事实 |
| EditionProfile | 模块、排序、Prompt、布局和渠道的组合预设 | 默认选择可解释 |
| EditionSpec | 一期内容的稳定结构化契约 | 多 Renderer 共享，不允许 Renderer 补事实 |
| TransferCase | 一笔潜在转会的长期事件 | 可中止、回退、官宣或辟谣 |
| TransferClaim | 某来源在某时点的具体主张 | 是可靠度评价的最小单位 |

公众号草稿箱切片已实现：`publication_records`（迁移 0020）记录草稿推送，控制台提供「公众号草稿」页；真实上传/回读/复推通过，手机复核待完成；人工正式发布状态/恢复已修，真实正式发布尚未验收；全自动正式发布与音视频媒体 Artifact 仍属 Phase 17 规划。

## 术语

- `Publisher`：当前页面或消息的发布者。
- `Origin`：该主张能追溯到的原始机构或记者。
- `Independent source`：传播链上彼此独立的原始来源。
- `Confidence`：证据对事实的支持强度。
- `Importance`：事件对读者的编辑价值。
- `Daily Delta`：同一 Story 相比上一次日报的新变化。
- `Content Priority`：Story 在当前情境下的编辑优先级，不等同于 Confidence。
- `Transfer Probability`：某 TransferCase 达成的估计，与记者可靠度和消息 Confidence 分离。
- `RenderArtifact`：EditionSpec 经模板/渠道渲染得到的文件，不是新的事实源。

## 待确认

- “重大新闻”的人工定义和 Gold Set 负责人。
- 面向个人阅读还是公开/商业发布。
- 最终渠道和编辑风格。
- Phase 17 的渠道、素材、审核、更正/撤回和转会概率对外展示方式。
