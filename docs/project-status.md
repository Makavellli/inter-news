# 项目当前进展与下一阶段演进

- 更新日期：2026-09-06
- 当前版本：0.11.0
- 数据库迁移：0020
- 当前主线：Phase 10 影子运行观察与 MVP 验收
- 辅助能力：本地 Web 管理控制台与微信公众号草稿箱已集成
- 后续阶段：Phase 17 其余能力（音视频、正式发布/群发、多渠道）仍为规划，未获准实施；公众号草稿箱切片已按受控方式落地

## 当前已经具备

1. Phase 1～16 的采集、规范化、去重、来源追踪、Story、Fact、评分、中文编辑、Edition、分类/Context/排序、转会、信源发现/可靠度、比赛/国家队和 A/B 实验能力。
2. `run` 的 14 节点编排、Job/Stage/SourceRun、锁、断点续跑、进度和执行报告。
3. 51 个 CLI 叶子能力（44 个原有 + wechat 5 个 + calibrate 2 个）；`club-news web` 为第 52 个入口命令，不改变原有命令语义。
4. 本地管理控制台：总览、运行和节点契约、内容证据链、Edition/产物、信源、转会、比赛、质量/实验、只读配置、公众号草稿和操作队列；日报按采集时间窗过滤并按原文发布时间倒序，Story 列表支持范围过滤（默认可发布）与时间倒序，信源卡片支持单源试采集与健康快照生成。
5. FastAPI 查询接口、SQLite 持久化操作队列、单 Worker、幂等键、RBAC、SSE 事件、审计事件和安全 Artifact Resolver。
6. YAML 仍是静态配置事实源；控制台第一版不提供无审计配置写回，不增加任意 Shell/SQL/路径能力。
7. 微信公众号草稿箱对接：`club-news wechat preview|push|list|get|delete` 用 `wechat/` 梅阿查信使模板确定性渲染 Edition 并推送草稿（只进草稿箱、不自动发布）；`run` 末尾 `wechat` 节点在 `auto_push: true` 时自动推送；迁移 `0020` `publication_records` 幂等记录发布审计。
8. 编辑策略校准：`club-news calibrate collect|propose` 确定性采集人工纠偏信号/待观察言论，并用 LLM 生成经校验的调整提案（不自动应用，ADR-0019）。

## 当前仍需完成

Phase 10 的工程工具已就绪，但真正的验收证据尚未完成：

- 连续 7～14 天执行真实影子运行并录入 Gold Set。
- 每天人工核查 SourceRun；all-failed/partial 已传播到 Job 状态（FAILED 终止 / PARTIAL_SUCCESS + 自动推送降级），required Source 单独识别待实现。
- 校准 Phase 13 排序初始权重、Phase 14 转会概率和 Phase 15 可靠度样本。
- 处理 `dry-run` 文件副作用及 `report/cards` 重复渲染的兼容债务。
- 基于真实观察数据决定是否达到 MVP 1.0，不能因为 UI 完成而提前宣告验收。
- 名宿/媒体言论（Luis Alberto、Guti、Gautieri、Pazzini 等赛后评论）因 reporter provenance 缺失（置信度按 unknown=0.25 判 HOLD）未进入公众号草稿；后续补 `config/reporters.yaml` 收录名宿/评论员，或对署名评论放宽单源置信度后纳入。

## 下一阶段建议顺序

1. Phase 10 观察执行：使用 CLI 或控制台完成每日运行、SourceRun 检查、Story/Fact/Evidence 审核和 `evaluate/quality`。
2. 运行语义收口：required Source/DEGRADED、完全无副作用预览、report/cards 责任边界。
3. 控制台增强（仍不进入发布）：补充节点 Artifact 覆盖、统一 Problem Details、操作锁/取消边界、更多查询分页和 UI E2E。
4. MVP 决策：连续门槛达标后再标记 1.0；未达标则继续修规则和积累样本。
5. Phase 17 决策门：公众号草稿箱切片与人工触发的正式群发（ADR-0020）已落地；定时群发、音频、视频和有限发布仍需在渠道权限、素材许可、人工审核、更正/撤回和成本明确后讨论。
6. 分类与权重动态化（全自动化前移）：以确定性规则为基线，接入 LLM 语义分类（规则作降级与护栏），并基于 ReviewAction/Gold Set 反馈闭环生成“校准建议”，按实验模式（`experiment run/decide`）版本化写回、可回滚；为全自动发布前的每个环节（采集/分类/排序/编辑/校验）增加可观测、可审计、可回滚的闸门。

## 演进护栏

- UI/API/CLI 必须继续调用同一业务实现，禁止出现第二套评分、事实、排序或渲染逻辑。
- 多俱乐部、远程多用户、PostgreSQL、对象存储和分布式 Worker 必须由真实容量或协作需求触发。
- 模板和前端只能表达已有 Edition/Fact，不得创造事实或改变 Confidence/Priority。
- 新信源继续执行 Dossier、ToS、robots、许可和验证日期流程。
