# 项目 CodeGraph 图谱

2026-10-04 按用户要求首次生成索引，使用已安装的 CodeGraph 1.6.1，没有安装或升级插件。

## 已生成的图谱

| 产物 | 内容 |
| --- | --- |
| 项目根 `.codegraph/codegraph.db` | 本机可查询的完整索引；166 个文件、2420 个节点、7277 条关系（含 v4 素材、微信节点状态和分享卡片生成） |
| [核心调用关系图](core-calls.md) | 从实际 calls 边筛选的 46 个业务函数/方法、61 条调用边；含文件与行号 |
| [Mermaid 图源](core-calls.mmd) | 可复制到支持 Mermaid 的工具中继续查看/调整 |
| 本机 `outputs/verification/2026-10-04/codegraph/project-graph.json` | 完整文件、节点和边的可携带 JSON 快照；不含原文代码块、密钥、业务数据库 |
| 本机 `outputs/verification/2026-10-04/codegraph/core-callgraph.json` | 核心调用关系的 JSON，保留 CodeGraph 节点 ID、代码位置和边 |

索引统计含测试、迁移、配置和前端，不是仅生产业务代码。语言覆盖 Python、YAML、JavaScript、TypeScript/TSX、XML；HTML 品牌模板和 Markdown 文档不在这次静态语言索引覆盖内，应直接对照文件。配置文件可能计入文件数而没有符号节点，因此文件数不等于 `file` 节点数。

CodeGraph 是静态代码关系分析，动态分支、反射和外部服务结果仍需源码与运行证据核查；图中的调用边不表示某次 run 确实执行了它。核心图从索引筛选生成，没有手工补造 calls 边。更便于理解业务先后关系的架构/流程图见 [运行机制与调整指南](../onboarding/09-system-operation-and-adjustment-guide.md)。

索引、完整 JSON 和联调输出是本机生成产物，已通过 `.gitignore` 隔离；人类可读的图和说明留在 docs。生成时检查了索引文件清单，未包含 `.env`、data、outputs、虚拟环境或 node_modules。未来文件变化后需要同步，本文统计是核查快照。

## 如何用于针对性调整

在项目根目录执行：

```powershell
codegraph status
codegraph sync
codegraph explore "run_pipeline _dispatch _collect_inline"
codegraph explore "score_stories rank_stories _content_priority"
codegraph explore "classify_stories build_editorial_contexts _build_modules_from_rank"
codegraph explore "push_edition_draft build_draft_article render_wechat_draft_html sanitize_wechat_html"
codegraph explore "load_template_assets embed_preview_assets upload_template_assets"
codegraph explore "build_card_metadata build_draft_article WechatCardPolicy"
codegraph explore "ConsoleService.execute_operation OperationWorker create_app"
codegraph explore "run_experiment propose_calibration"
```

MCP 插件使用同一项目路径 `D:/Product/inter/inter-news-new` 调用 `codegraph_explore`。查询包含准确函数名或文件路径，可返回当前源码、上下游调用者及相关测试。先定位目标，再核对配置，最后检查 CLI/Web/run 共享入口的影响范围。

推荐走读路线：`run_cmd → run_pipeline → _run_stage → _dispatch`；编排支路 `_compose_default_edition → compose_edition → resolve_input_snapshot/_build_modules_from_rank`；渠道支路 `push_edition_draft → build_draft_article/render_wechat_draft_html → sanitize_wechat_html → WechatClient.add_draft`。后者是多个函数的实际调用路径归纳，非单一函数直接依次调用所有节点。

本机完整 JSON 由 `outputs/verification/2026-10-04/export-codegraph.py` 从 CodeGraph SQLite 只读导出；该脚本依赖当前索引 Schema，插件升级后须先确认表结构。重新生成 docs 图时运行该脚本，文档核查日期/统计需要同步更新。
