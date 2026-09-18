# 配置目录

当前文件是 `schema_version: 1` 的评审基线，通过 `club-news config validate` 做类型与跨文件校验。候选信源仍默认关闭，不代表已经可抓取或获得使用许可。

约定：

- YAML 是静态配置的唯一事实源；数据库只保存运行时快照、配置哈希和处理结果。
- `enabled: false` 的候选信源必须完成可访问性、字段质量、ToS/robots、版权和频率验证后才能启用。
- 密钥只从环境变量或未来的密钥管理设施读取，不写入 YAML；`config show` 会对疑似密钥字段脱敏。
- 配置 Schema 变更通过版本迁移和 ADR 评审，不直接改字段语义。

已实现：`editorial.yaml`（Profile/内容模块/模板注册表）、`prompts.yaml`（Prompt 注册表）、`classification.yaml`（Story 类别/球队范围）、`contexts.yaml`（可叠加 Editorial Context 与信号）、`ranking.yaml`（层级/分项权重/强规则）、`transfers.yaml`（转会 Claim 关键词、阶段映射与概率模型）、`reliability.yaml`（先验/窗口/最小样本/Outcome 权重）、`match.yaml`（开球前后 Context 窗口与权重）、`wechat.yaml`（微信公众号草稿箱接入：模板、密钥环境变量、草稿默认字段）。

`wechat.yaml` 已作为 Phase 17 的公众号草稿箱切片落地（`club-news wechat preview|push|list|get|delete|publish`，流水线只推草稿、正式群发仅人工触发且受 `publish_mode` 闸门保护，ADR-0020）。通用多渠道 `channels.yaml` 仍规划，建议 Schema、职责和实施顺序见 `docs/design/modular-editorial-platform.md`，不得提前在业务代码中假定其字段。
