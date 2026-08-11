# ADR-0014：以 Transfer Claim 为单位的转会情报与可靠度反馈

- 状态：Accepted（Phase 14 已实现，2026-08-11）
- 日期：2026-08-11

## 背景

转会报道会经历传闻、接触、谈判、报价、协议、体检、签约和官宣。仅以“最终是否官宣”评价记者会错误处罚“体检消息正确但因体检失败取消”等情况，也无法区分一名记者对不同主题和 Claim 类型的能力。

## 决策

- 引入长期 `TransferCase`，聚合一笔潜在交易在多日内的阶段变化。
- 信誉评价以带时间戳的 `TransferClaim` 为最小单元，不以文章数量或最终转会结果直接计分。
- Claim Outcome 区分 confirmed、partially_confirmed、refuted、fabricated、aborted_external、changed_after_report、expired_unknown 和 superseded。
- 转载 Claim 追溯至唯一 origin，不能重复增加独立样本。
- Reporter/Organization 可靠度按 topic、claim_type 和评价窗口保存，并显示样本量、先验和可信区间。
- LLM 只抽取 Claim 与语义阶段；转会概率由可重放的校准模型计算并保存证据与分项。
- 官方确认是 TransferCase 终态，在转会模块优先展示；官宣前只展示带限定语的区间或等级。

## 后果

- 优点：可区分消息错误与客观状态变化；记者评价更公平；概率变化可解释和回放。
- 代价：需要长期样本、Outcome 人工核验、实体对齐和复杂状态机。
- 风险：公开展示记者评分可能有声誉与法律风险，默认仅用于内部编辑决策，公开方案需另行批准。

## 实施边界

Phase 14 先建立 Claim/Outcome 账本和人工核验；样本不足时不得启用自动动态信誉。Phase 15 才评估可靠度快照和概率校准。


## 实施边界与验收

- 已实现：迁移 `0015` 新增 `transfer_cases/transfer_claims/transfer_claim_evidence/transfer_claim_outcomes/transfer_probability_snapshots`；`config/transfers.yaml`（Claim 关键词、阶段映射、概率模型）；`club-news transfer / transfer-outcome` 命令。
- Claim 抽取为确定性规则版（英文为主，含少量意大利语模式），转载按 origin reporter 合并；LLM 辅助抽取留待后续迭代。
- Outcome 支持 confirmed/partially_confirmed/refuted/fabricated_or_unfounded/aborted_external/changed_after_report/expired_unknown/superseded；`aborted_external` 与 `changed_after_report` 不进入负面惩罚。
- 概率快照追加写并保存 feature breakdown、模型版本与证据截止时间，可回放解释；官宣终态不再输出区间。
- 验收：四篇转载同一记者只形成一个独立 origin；外因中止不误罚 Claim；概率变化可回放；无法核验的 Claim 不自动计错。
