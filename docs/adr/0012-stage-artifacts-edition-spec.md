# ADR-0012：版本化阶段 Artifact 与 EditionSpec

- 状态：Accepted（Phase 11 已实现，2026-08-11）
- 日期：2026-08-11

## 背景

2026-10-30修订：快照冻结候选内容，并非冻结所有排序/Context/公众号补充元信息。同Profile/version/输入身份且内容一致时复用Edition；内容变化直接拒绝，须指定新profile_version，禁止删除旧Edition后重建。主run绑定确切采集集合/快照/Edition；详见[ADR-0021](0021-content-selection-consistency.md)。

当前独立 CLI 可以重算各阶段，但默认读取当前数据库状态，不能稳定指定某次上游输入。`daily_reports` 以俱乐部和日期唯一，结构固定为 headline/news/brief；内容编排、文件渲染和卡片生成边界不够清晰，无法支持同日多版本、多模板和多格式并存。

## 决策

- 每个稳定阶段以版本化 Artifact 声明输入、输出、范围、规则、配置和内容 hash，并记录 Artifact 依赖 DAG。
- 引入 `EditionSpec` 作为 Story/Fact 与渠道 Renderer 之间的稳定编辑契约。
- 将 `compose` 与 `render` 分开：前者决定模块和内容，后者只确定性呈现。
- 同一业务日期允许多个 EditionProfile；同一 Edition 允许多个 RenderArtifact。
- 当前 `report` 作为兼容入口保留，迁移期等价于 `compose + default render`；旧 DailyReport 不立即删除。
- 独立重放应支持固定 `input_run_id/input_snapshot_id` 与 `as_of`，防止读取未来数据。

## 后果

- 优点：阶段真正可重放；同日多版本不互相覆盖；模板、渠道和内容解耦；审计链完整。
- 代价：需要新增 Artifact/Edition 表、兼容迁移和更多存储空间；CLI 需要同时处理默认输入选择与显式快照。
- 风险：若未限制 Artifact 保留期会持续增长；实施 Phase 11 时必须定义清理和引用保护策略。

## 实施边界与验收

- 已实现：迁移 `0013` 新增 `input_snapshots` 固定输入快照；`compose` 支持 `--input-snapshot/--as-of/--input-run`；Artifact DAG 边（快照→Edition→Render）与保留清理策略；同日多 Profile 并列；`report` 作为旧日报+默认 Edition 的兼容入口保留。
- 验收：同一快照重放不受未来新闻影响；相同输入/配置/规则得到相同 Edition 内容 hash；同日两个 Edition 不覆盖；`run/report` 兼容测试通过；Artifact 引用、保留和清理策略有文档与测试（见 `tests/test_phase11.py`、`docs/design/modular-editorial-platform.md` 第 5/20 节）。
- 详细表结构和验收见 `docs/design/modular-editorial-platform.md`。
