# 业务流程

## 当前主流程（已实现）

1. 外部调度触发 `run --club inter`。
2. 载入配置、记录版本/hash，获得 Job lock。
3. 按 Source 采集，单源独立记录成功/失败。
4. 标准化并精确去重。
5. 识别 publisher、origin、reporter 和转载关系。
6. 聚合 Story，计算与昨日相比的 Delta。
7. 抽取 Fact，绑定支持/反驳 Evidence，保留冲突。
8. 分别计算 Confidence 和 Importance，再执行 Classification、Editorial Context 与 Rank。
9. 对选中 Story 执行受 Fact 约束的中文编辑。
10. 生成兼容 DailyReport 与默认 Edition/RenderArtifact，渲染 Markdown/HTML/卡片，写 execution report，释放锁。
11. （`config/wechat.yaml` 的 `auto_push: true` 且已配置密钥时）`wechat` 末节点把默认 Edition 推送为公众号草稿，写 `publication_records`；未配置密钥时记为 SKIPPED 并记录原因（Job 不因此失败）。

`compose` 已能用 `--input-snapshot/--as-of/--input-run` 固定上游输入；更早的 collect～edit 阶段仍只有部分 Artifact 覆盖，历史 StageRun 不得用当前数据库状态反推原输入。

## Phase 17 目标流程（规划；步骤 1～4 已由 Phase 11～16 实现）

1. 固定 Story/Fact/BaseDecision 输入快照和 `as_of`。
2. 生成可叠加 EditorialContext。
3. 将 Story 分配到 ContentModule，执行发布资格、层级和动态排序。
4. 根据 EditionProfile 生成 EditionSpec。
5. 同一 EditionSpec 可渲染多套文字模板，或进入音频/视频生产。
6. 人工审核后导出或进入渠道草稿箱；发布失败不回滚事实链。（公众号草稿箱切片已实现且真实上传/回读/复推通过，手机样式复核待完成；人工正式发布状态/恢复已修，真实正式发布尚未验收；音视频和全自动正式发布仍规划）
7. 转会 Claim Outcome 和人工纠正反馈到后续可靠度快照。

## 主要异常路径

- 独立 `collect`：单 Source 失败继续，部分失败记 `PARTIAL_SUCCESS`，全部失败记 `FAILED`。
- 完整 `run`：all-failed 时流水线终止并记 Job `FAILED`，partial 失败记 `PARTIAL_SUCCESS` 且公众号自动推送降级跳过；required Source 状态尚未单独识别，Phase 10 人工审核仍需抽查 SourceRun。
- 必需权威 Source 失败后生成 `DEGRADED` 草稿是目标策略，当前缺少 required Source 配置，不得写成已实现发布闸门。
- AI 失败：保留确定性中间结果，从语义阶段重跑。
- 冲突事实：进入冲突组，正文只能表述“不同来源存在差异”。
- 重复触发：活动锁有效时拒绝；过期锁按 heartbeat 和产物完整性恢复。

### 待确认

- required Source 清单、`run` 状态传播和允许发布的最低覆盖。
- 人工审核入口、批准状态和驳回后的修订流程。
- StageArtifact 保留期、首批 Profile、Context/模块权重和渠道审批流程。
