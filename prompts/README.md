# Prompt 目录

当前业务 Prompt 的唯一注册表是 `config/prompts.yaml`；已注册中文润色 Prompt `polish.zh.v1`。本目录保留 Prompt 治理说明，不再存放与 YAML 重复的业务 Prompt 文件。每个新增或升级的 Prompt 必须：

- 具有稳定 ID 和版本；
- 明确输入、允许使用的事实范围与 JSON 输出 Schema；
- 将采集内容声明为不可信数据，防止网页中的提示注入影响系统指令；
- 使用固定评测样本验证事实引用、冲突保留与无来源事实为零；
- 在变更时记录兼容性和回归结果。

Phase 12 已将中文润色系统 Prompt 迁入版本化 Registry，Provider 代码只保留故障回退默认值。后续可按分类、Fact/Claim 抽取、标题/正文、播报稿和分镜等用途分别注册；Prompt 不与视觉模板共用版本，也不能改变 Confidence、排序或事实关系。
