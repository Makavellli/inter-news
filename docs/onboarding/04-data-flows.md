# 数据链路

## 数据路径

截至2026-11-05的完整数据选择、版本和公众号边界见[采编到公众号草稿指南](09-system-operation-and-adjustment-guide.md)。事件选稿发生在report内部，独立旧快照重放不自动套用新选稿。

| 阶段 | 输入 | 输出 | 质量控制 |
| --- | --- | --- | --- |
| Collect | SourceConfig、时间窗 | NewsItem、RetrievedArtifact、实际输入ID集合 | timeout、限流、响应限制、原文修订 |
| Normalize | NewsItem | 规范URL/正文/时间及hash | URL/时间/文本规则版本 |
| Deduplicate | NewsItem | 唯一文章/重复关系 | 精确键与疑似重复分开 |
| Provenance | 文章与记者字典 | ProvenanceEdge | 证据片段、未知不猜 |
| Cluster | 当前原文与出处 | Story及成员 | 保守规则聚类，不等同跨期刊物选稿 |
| Facts | Story 材料 | Fact/Evidence/Conflict | JSON Schema、无来源为零 |
| Decision | Fact、Story | 发布层级与解释 | Confidence/Importance 分离 |
| Edit | 选中 Story、Fact、原始材料 | 中文标题与正文 | 不得超出材料与 Fact |
| Report | 本次候选快照、已推稿历史 | 选稿结果快照、Edition及兼容日报 | 主体/时间窗/归并/历史引用校验，未完成编辑不放行自动草稿 |
| Render | DailyReport | JSON/MD/HTML/Card | HTML 转义、manifest/hash |

Phase 11/12 已实现链路：

| 阶段 | 输入 | 输出 | 质量控制 |
| --- | --- | --- | --- |
| Snapshot | Decision/Story/Fact | `input_snapshots` | 内容 hash、`as_of` 上限、幂等复用 |
| Compose | 快照、Profile | EditionSpec | Fact/Source 引用完整、确定性 |
| Render | EditionSpec、Template | Markdown/HTML Artifact | 模板不增事实、manifest/hash |

Phase 13 已实现链路：

| 阶段 | 输入 | 输出 | 质量控制 |
| --- | --- | --- | --- |
| Classify | Story 材料、Source 角色 | StoryClassification | 关键词规则版本、权威源兜底 |
| Context | 分类密度、人工覆盖 | EditorialContext | 信号证据、可叠加权重 |
| Rank | Decision、Context、Review | RankDecision | 强规则、分项、版本、可解释 |
| Review | 人工动作 | ReviewAction | 操作者/原因/失效时间审计 |

Phase 14 已实现链路：

| 阶段 | 输入 | 输出 | 质量控制 |
| --- | --- | --- | --- |
| Transfer Extract | 转会类 Story、来源 | TransferCase/Claim/Evidence | origin 合并、阶段推进、可追溯 |
| Outcome | 人工核验 | ClaimOutcome | 八类口径、外因中止不处罚 |
| Probability | Case、Outcome | ProbabilitySnapshot | 可回放、feature breakdown、区间 |

Phase 15 已实现链路：

| 阶段 | 输入 | 输出 | 质量控制 |
| --- | --- | --- | --- |
| Discovery | 文章外链、人工提交 | SourceCandidate/Evidence | 只提名候选、Dossier 审批 |
| Health | source_runs | SourceHealthSnapshot | 成功率/延迟/连续失败/新鲜度 |
| Reliability | Claim Outcome | ReliabilitySnapshot | Beta 更新、样本/区间、可追溯 |

Phase 16 已实现链路：

| 阶段 | 输入 | 输出 | 质量控制 |
| --- | --- | --- | --- |
| Fixture/Lineup | 结构化录入 | Fixture/Lineup/Appearance | 幂等修订、来源 URL |
| Callup/Squad | 征召/归属录入 | Callup/SquadMembership | 有效期、成员过滤 |
| Context 融合 | 赛程/征召 | EditorialContext | 开球前/中/后权重 |

Phase 17 规划链路：

| 阶段 | 输入 | 输出 | 质量控制 |
| --- | --- | --- | --- |
| Channel Produce | EditionSpec、渠道 Profile、授权素材 | 公众号/音频/视频 Artifact | Provider/素材许可/QC |

| Review/Publish | Artifact | 审核与发布记录 | 人工闸门、远端防重复创建与恢复待收口 |

> 公众号草稿与人工正式发布切片已有代码（迁移 `0020` `publication_records`、ADR-0020）；真实草稿上传/回读/复推已通过，手机复核待完成，真实正式发布未验收。音频/视频 Artifact 与全自动正式发布仍属 Phase 17 规划。时间窗、Story 重建、编辑范围和公众号补图的实际边界见 [运行机制与调整指南](09-system-operation-and-adjustment-guide.md)。

## 时间与重放

- 时间统一存 UTC，原始文本和时区保留。
- 中间契约和规则有版本，同一版本输入可重放。
- `compose` 从固定输入快照生成 EditionSpec：`--as-of` 限制可见数据上限，`--input-run` 复用指定运行快照；同一内容 hash 幂等复用快照。
- `outputs/` 是可检查产物，不是数据库的替代品。

## 数据质量重点

重复、误聚类、遗漏、错误出处、无来源事实、冲突丢失、过期新闻和错误业务日期。
