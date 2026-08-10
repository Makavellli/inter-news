# 数据链路

## 数据路径

| 阶段 | 输入 | 输出 | 质量控制 |
| --- | --- | --- | --- |
| Collect | SourceConfig、时间窗 | RetrievedArtifact | timeout、限流、响应限制 |
| Normalize | 原始响应 | NewsItem | URL/时间/文本规则版本 |
| Deduplicate | NewsItem | 唯一文章/重复关系 | 精确键与疑似重复分开 |
| Provenance | 文章与记者字典 | ProvenanceEdge | 证据片段、未知不猜 |
| Cluster | 文章、实体、出处 | Story | 人工 fixture、AI 只复核 |
| Facts | Story 材料 | Fact/Evidence/Conflict | JSON Schema、无来源为零 |
| Decision | Fact、Story | 发布层级与解释 | Confidence/Importance 分离 |
| Report | 选中 Story | DailyReport | Schema 校验、链接完整性 |

## 时间与重放

- 时间统一存 UTC，原始文本和时区保留。
- 中间契约和规则有版本，同一版本输入可重放。
- `outputs/` 是可检查产物，不是数据库的替代品。

## 数据质量重点

重复、误聚类、遗漏、错误出处、无来源事实、冲突丢失、过期新闻和错误业务日期。
