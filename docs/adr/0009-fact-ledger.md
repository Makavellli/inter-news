# ADR-0009：Fact Ledger 与 AI Provider 边界

- 状态：Accepted
- 日期：2026-08-10

## 决策

- `facts` + `fact_evidence` 保存可发布声明及其支持/反驳证据；无证据的事实不落库。
- 冲突事实进入 `contradiction_group_id`，状态置为 conflict，正文只能表述差异。
- AI Provider 为端口：MockProvider 用于离线测试；CodexProvider 为 CLI 适配器，CI 默认禁用。
- 网页内容视为不可信材料，规则与 Mock 只从结构化字段生成候选。

## 后果

- 优点：无来源事实为零的约束可验证；冲突不被静默覆盖。
- 代价：规则抽取覆盖有限，产品化阶段需要真实 LLM Provider 与评测。
