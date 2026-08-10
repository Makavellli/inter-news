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
- 阅读 CI workflow，确认本地命令一致。

## 第 4 天：走读路线图

- 选择即将实施的 Phase；
- 把范围、非范围、契约、测试、指标和回滚拆成 Issue 草案；
- 不提前实现后续 Phase。

## 第 5 天：低风险实践

可选任务：补充 fixture 设计、Source Dossier、术语说明、CI 文档或配置错误样例；不建议新人第一周直接写真实网页解析和评分公式。

## 自检

- [ ] 我知道当前只有 V0 骨架。
- [ ] 我能解释 YAML 与 SQLite 的分工。
- [ ] 我能解释 publisher 与 origin 的区别。
- [ ] 我知道 AI 输入为何是不可信材料。
- [ ] 我能运行全部质量门禁。
- [ ] 我知道首个业务 Phase 的退出条件。
