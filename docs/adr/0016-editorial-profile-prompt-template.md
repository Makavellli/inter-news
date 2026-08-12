# ADR-0016：EditionProfile、Prompt 与渲染模板注册表

- 状态：Accepted（Phase 12 已实现，2026-08-11）
- 日期：2026-08-11

## 背景

Phase 11 引入 EditionSpec 后，内容编排、写作风格与视觉呈现仍然混在代码里：中文润色系统 Prompt 硬编码在 Provider，Renderer 品牌与 CSS 写在 `render/edition.py`，同日只能有一种固定栏目。需要把“编辑预设”“写作提示词”和“视觉模板”分别注册、校验并解耦。

## 决策

- 新增 `config/editorial.yaml` 作为 EditionProfile 与渲染模板注册表；`config/prompts.yaml` 作为 Prompt 注册表（版本、用途、输入/输出 Schema、允许 Fact 状态、Provider 要求与降级策略）。
- `compose` 只消费 EditionProfile 与输入快照产生 EditionSpec；`render` 只消费 EditionSpec 与模板主题，模板不得携带或增加事实。
- 同一 Edition 可渲染多个模板；模板 ID 必须注册，未注册模板直接报错，不静默降级。
- 中文润色系统 Prompt 从 Provider 代码迁入 Prompt 注册表，代码仅保留回退默认值。
- 官方来源判定改为 Source 的 `authority` 角色，不再硬编码具体信源 ID。
- `report` 在迁移期保留为“旧 daily_reports + compose 默认 Edition + 默认模板渲染”的兼容入口。

## 后果

- 优点：内容、风格与视觉解耦；新 Profile/模板只需改配置；Prompt 可版本化并回归；官方来源判断随信源配置变化。
- 代价：配置数量增加，需交叉引用校验；模板 ID 变更需要显式迁移；旧 `report` 在迁移期同时写两套产物。
- 风险：模板主题若引入非视觉字段可能污染内容契约，故主题仅允许品牌标题、副标题与配色。

## 实施结果与后续边界

本 ADR 批准的 Profile/Prompt/模板注册与多渲染已在 Phase 12 落地；模块动态排序、Context 与 RankDecision 随后已按 ADR-0013 在 Phase 13 落地。Phase 17 的渠道生产与发布不由本 ADR 批准。详细设计见 `docs/design/modular-editorial-platform.md` 第 6/7 节。
