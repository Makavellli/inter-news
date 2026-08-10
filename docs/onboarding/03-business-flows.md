# 业务流程

## 目标主流程（尚未实现）

1. 外部调度触发 `run --club inter`。
2. 载入并冻结本次配置版本，获得 Job lock。
3. 按 Source 采集，单源独立记录成功/失败。
4. 标准化并精确去重。
5. 识别 publisher、origin、reporter 和转载关系。
6. 聚合 Story，计算与昨日相比的 Delta。
7. 抽取 Fact，绑定支持/反驳 Evidence，保留冲突。
8. 分别计算 Confidence 和 Importance。
9. 依据编辑策略选择 Story，生成 DailyReport JSON。
10. 渲染 Markdown/HTML/卡片，写 execution report，释放锁。

## 主要异常路径

- 可选 Source 失败：继续运行并记 `PARTIAL_SUCCESS`。
- 必需权威 Source 失败：只生成 `DEGRADED` 草稿，禁止自动发布。
- AI 失败：保留确定性中间结果，从语义阶段重跑。
- 冲突事实：进入冲突组，正文只能表述“不同来源存在差异”。
- 重复触发：活动锁有效时拒绝；过期锁按 heartbeat 和产物完整性恢复。

### 待确认

- required Source 清单和允许发布的最低覆盖。
- 人工审核入口、批准状态和驳回后的修订流程。
