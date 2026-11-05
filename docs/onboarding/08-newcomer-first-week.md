# 新成员第一周指南

## 第 1 天：理解产品边界

- 阅读 `README.md`、需求审核与 ADR。
- 用 5 分钟解释为什么 Duplicate、Story、Fact 三者不能合并。

## 第 2 天：理解架构与配置

- 阅读 `docs/architecture.md` 与 `config/README.md`。
- 检查一次配置草案，列出已确认和待确认字段。

## 第 3 天：运行工程门禁

- 使用 `uv` 创建环境；
- 运行 CLI、Ruff、mypy 和 pytest；
- 涉及前端时，在 `web/` 运行 `npm run lint` 与 `npm test`；
- 阅读 CI workflow，确认本地命令一致。

## 第 4 天：走读路线图

- 确认当前 Phase 1～16 已实现、Phase 10 影子运行观察待执行；公众号真实草稿上传/回读/复推已通过，手机与真实正式发布验收待完成，Phase 17 其余能力规划中；
- 阅读 `09-system-operation-and-adjustment-guide.md`，用 CodeGraph 走读一条采集→Edition→公众号调用路径；
- 阅读 `docs/design/modular-editorial-platform.md`，选择一个未来 Phase 做只读设计走查；
- 把范围、非范围、契约、测试、指标和回滚拆成 Issue 草案；
- 不提前实现后续 Phase。

## 第 5 天：低风险实践

可选任务：补充 fixture 设计、Source Dossier、术语说明、CI 文档或配置错误样例；不建议新人第一周直接写真实网页解析和评分公式。

## 自检

- [ ] 我知道当前是 `0.11.0`，Phase 1～16、本地 Web 管理控制台与 A/B 实验已实现，Phase 10 影子运行观察待执行，Phase 17 公众号切片已有代码，其余规划中。
- [ ] 我能解释 YAML 与 SQLite 的分工。
- [ ] 我能解释 publisher 与 origin 的区别。
- [ ] 我知道 AI 输入为何是不可信材料。
- [ ] 我能运行全部质量门禁。
- [ ] 我能启动本地控制台，并知道它不得用于公网监听。
- [ ] 我能区分旧 DailyReport 兼容模型与新的 EditionSpec/多模板渲染链路。
- [ ] 我知道 Phase 10 和下一个规划 Phase 的退出条件。
