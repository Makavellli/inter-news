# ADR-0019：LLM 辅助的编辑策略动态校准（提案-校验-人工批准）

- 状态：Accepted（已实现首个切片，Unreleased，2026-08-23）
- 日期：2026-08-23

## 背景

分类/排序规则长期是手工维护的静态 YAML（关键词、类别顺序、权重），随新闻量增长会出现误分类/误排序。
目标是把“发布前所有环节自动化”，但项目既有红线是“任何自动改权重必须先过标注集与 ADR 决策门”，
且“LLM 只用于受约束的语义判断/生成”。因此直接让 LLM 改配置不可行，需要一条“提案 -> 校验 -> 实验 -> 人工批准”的闭环。

## 决策

- **LLM 只做提案生成，永不自动应用**：`calibrate propose` 输出的调整建议（分类关键词增删、排序权重、理由）
  必须通过确定性校验（已知类别/权重名、权重 0~1、关键词非空且小写），不通过的项目进 warnings 丢弃。
- **信号采集是确定性 Python**：`calibrate collect` 从人工 `review_actions`（demote/pin/hide/change_module）
  与发布决策中提取偏差；同时把“待完善来源画像的名宿/媒体言论”（category=press/general 且 publish_level=hold）记录成 held_commentary，
  供后续逐步完善（ADR-0018 遗留项）。
- **落地方式分两步**：① 人工 review 提案后手工改 YAML；② 或把提案转成 `experiment run --override` 做 A/B，
  用现有 `experiment decide --winner --write-back` 带备份与审计写回。没有“一步到位的自动改权重”。
- **Provider 复用 config/ai.yaml**：mock 默认（离线可测，返回空提案），openai_compat 走真实模型；
  提示词注册在 `config/prompts.yaml`（`calibration.propose.v1`）。

## 后果

- 优点：每个环节可观测（信号 JSON、提案 JSON）、可复现（确定性校验）、可回退（实验写回带备份）；
  名宿/媒体言论先入账，后续补 reporter provenance 即可纳入发布。
- 代价：LLM 提案质量依赖信号数量；无 review 动作时 `review_disagreements` 为空，提案只能靠 held_commentary 与人工经验。
- 风险：LLM 可能给出范围外的值——由确定性校验兜底；关键词误删可能影响既有分类——由人工 review + A/B 把关。
- 兼容性：不改任何现有命令/配置语义；新增 `calibrate collect|propose`，产物写 `outputs/<date>/<club>/calibration/`。

## 未关闭的既有边界

- 名宿/媒体言论的 reporter provenance（`reporters.yaml`）尚未补齐，故 held_commentary 仍不进 Edition；
  补齐后需要同步校准置信度路径（single_reported=0.65 目前被 unknown=0.25 覆盖）。
- `calibrate propose` 的 codex provider 暂不支持（可选 mock/openai_compat）。
- 自动“闭环写回”仍需独立批准与更多标注样本，本 ADR 不授权。
