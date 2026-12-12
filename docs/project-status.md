# 项目当前进展与下一步执行任务

2026-12-12 用户取消本项目赛前分析模块，比赛数据分析另建系统。当日数据池、API、Web 工作台及配套改动已在开发分支撤销，未合入 main，模型实验文件和临时运行产物已清理。后续不安排该功能的开发或上线。原研究、科莫 P0 代码及历史样稿保留，不影响现有比赛新闻和公众号业务。见[清理记录](operations/2026-12-12-prematch-cancellation.md)。

2026-12-12 按用户非商用、注明来源的明确指令接入 Football Italia 国米 RSS，当前启用信源为 Inter Official、FCInterNews 和 Football Italia。通用 RSS 适配器读取 Feed 内完整正文与署名，保留段落和原文 URL，图片说明不混入新闻事实，首张有效图片作为封面候选。评分规则版本 3 以 0.60 将其作为限定媒体候选，主体过滤、来源去重与冲突 HOLD 保留；站方许可记录与用户启用决定见[信源档案](dossiers/football_italia.md)。未新增数据库迁移、定时任务或正式发布能力。

2026-12-08 工作区收口：公众号主流程已支持冻结原文审稿、自动修订、整期复审、备用模型接手、持久化修订检查点，以及上传断连对账和远端回读验收。临时故障通过原操作队列按60/180/600秒有限补推，进程直接中断也有恢复保护；Web显示次数、下次时间、事件和需要处理的原因。部分信源失败保留PARTIAL_SUCCESS，成功采集稿件继续处理。模型连接与任务分配、输出预算和Web重启可从页面管理。无新数据库迁移、无新增正式发布能力，影子运行和手机视觉验收仍待完成。见[ADR-0026](adr/0026-wechat-draft-review.md)、[ADR-0027](adr/0027-wechat-delivery-recovery.md)。已推送的历史回执不代表远端草稿持续存在，当前送达状态以验收记录为准。

2026-11-05 按用户确认的“综述＋重要人物采访可单列”修正事件选稿：同场重复战报/同一采访转述归并，对照已推稿排除跨期纯回顾，提名等新进展与独立评论保留。补采FCInterNews作者/身份/栏目，polish v6明确评论归属。策略、计划、候选与历史证据冻结进新快照，原稿保留，无迁移。258项Python回归及前端lint/build/2项测试通过。11月4/5日数据在独立库回放；今日复核版9条，头条为恢复训练，重复回顾及重复MVP移除，最佳进球提名保留，评论有Mattia Zangari署名。Edition `9f50d1be-7098-4143-a4cc-40327a88534a`已按用户授权登记生产库并上传，9标题/41段正文/13张图片身份、顺序和位置及外部标题/简介回读通过，原稿保留，复推复用，草稿1→2，无正式发布；Web显示pushed。证据`outputs/verification/2026-11-05/editorial-coverage/`，见[ADR-0025](adr/0025-event-coverage-and-byline.md)。语义分组仍需影子运行抽查，手机复核未完成。

2026-11-01 同源正文更新修复已完成：同原站 ID 的新正文追加不可变修订，聚类和本次输入使用新修订，纯日期刷新不能放行旧正文；官网详情日期二次检查，polish Prompt v5 排除媒体自身订阅/导流推广。最新22条修订为21条，欧冠旧预告替换为北京时间11月4日客战费耶诺德的新赛程稿，移除WhatsApp推广，其余20条标题/正文/来源保持。独立Edition `11e65bde-7581-47b7-9c72-0c696f97ccb6` 已上传，远端21标题/103段正文/全部图片位置、标题简介及复推复用通过，草稿3→4，原稿/原快照/原运行/旧原文保留，未正式发布。245项Python回归、Ruff/格式/mypy/pre-commit与前端lint/build/2项测试通过，Web已重启。证据 `outputs/verification/2026-11-01/source-revision-repair/`；设计见[ADR-0023](adr/0023-source-content-revisions.md)。手机视觉仍待人工复核，无新迁移。

2026-10-31 主体范围与正文图集修复已上线: `editorial.primary_subject_only: true`, 综合Profile v3、polish Prompt v4。原24条逐项复核后保留17条、排除7条（包括那不勒斯目标、足协选举、米兰宴会）, 保留国米外租球员表现。官网正文10张德比照片从正文组件提取并随快照/Edition冻结, 逐段插图, 缺少主体判断或必需正文图失败时停止自动建稿。独立修订Edition `a013cd5f-6857-4d52-959a-f1ae5562d834` 已上传, 17标题/77段正文/10张德比图及全部图片位置远端回读通过; 旧稿、原中文稿和原运行保留, 草稿总数2→3, 同Edition复推复用, 无正式发布。证据 `outputs/verification/2026-10-31/scope-and-gallery/draft-push-verification.json`, 详见[ADR-0022](adr/0022-club-scope-and-body-media.md)。手机视觉仍待人工复核。240项Python回归、Ruff/格式/mypy/pre-commit及前端lint/build/2项测试通过; Web已重启, 可发布列表17条、新版状态pushed。

2026-10-30用户随后授权推送修正版：Edition `de54eee3-ca1f-49ef-9197-24a3c703c4d3`已从独立回放库按最小依赖新增登记到生产库并上传，27条标题/141段正文、外部标题/简介全部回读通过；原草稿保留，远端总数1→2，同Edition复推复用，Web显示pushed，无正式发布。证据`outputs/verification/2026-10-30/content-repair/draft-push-verification.json`及`draft-promotion.json`。

2026-10-30 内容一致性修复：完整run按本次实际抓取集合绑定编辑/日报/快照/确切Edition，续跑继承原采集健康度（旧记录无绑定或配置变化时拒绝）。综合Profile v2列全栏目、合格候选不限量并校验漏配；新增逐条selection/coverage审计。聚类v2采用24小时跨度、0.90阈值且禁止同源异URL模糊合并；FCInterNews以0.60限定报道入候选，未知/冲突继续HOLD，不增加独立origin。详见[ADR-0021](adr/0021-content-selection-consistency.md)。required Source、Context历史密度和Story稳定ID仍待实现。

本次原文回放与修正版预览写入`outputs/verification/2026-10-30/content-repair/`，独立数据库处理，未修改生产数据或远端旧草稿。测试与最终回放计数见该目录验收记录。

- 核查与联调日期：2026-10-03～10
- 当前版本：0.11.0；迁移 0020，无新增 Schema
- 实施范围：维护已存在的公众号切片；其余 Phase 17 能力仍为规划

## 结论

2026-10-10 用户确认本轮优先排序解释与人工调整 WebUI，默认中文目标为球迷刊物风格。本轮内容工作台增加当日分项贡献、强规则、人工历史与完整纠偏入口；修复 Web 换栏目动作名、旧动作抢占，并保护 HOLD 不被人工层级动作绕过，新增 reset 保留审计。重算后可用原输入快照/独立版本生成调整稿，旧 Edition 和草稿保留。206 项 Python 测试、前端 lint/build/2 项测试通过；Web 表单预填、所选日期与生成调整版经过回归，但真人浏览器操作尚未验收。新信源分组、社交账号、Prompt/权重编辑器仍规划，详见 [产品计划](design/editorial-workbench-product-plan.md)。无新 Schema。

2026-10-10 白名单后重试验证已通过鉴权，但旧 Edition 2f262a6b 的本地 pushed 回执在远端返回 40007，完整草稿列表也不含该 ID；当前仅有另一份旧稿，不能把本地 pushed 等同于远端仍存在。未推断旧稿删除/发布原因、未删除或覆盖旧记录。以原输入快照和 repush-20261010-v1 独立版本生成 Edition `443c7c24-5e60-4f18-b1ca-d0cef20a1f6c`，全部模块与原稿严格一致，再上传通过；标题/简介/正文回读、远端列表、旧草稿保留与复推复用通过，草稿总数从 1 到 2。未重新采集/翻译或正式发布。证据：`outputs/verification/2026-10-10/wechat-preserved-repush-verification.json`；远端回执对账入口纳入后续可靠性任务。57 份 Markdown 链接与过时操作口径核查无遗留，证据为 `product-planning-doc-audit.json`；全局 AGENTS 未改。

2026-10-08 WebUI 运行 `a4d049cd` 已生成 Edition `7d5d68ce-53c2-4c39-9189-c39698d492e0`（13 条新闻及配图），微信末节点失败的实际原因是出口 IP `117.64.6.84` 被拒绝（40164），封面候选上传原先吞掉该错误而误报缺图。已修复 API 错误传播与失败审计；197 项测试及 Ruff/格式/mypy/pre-commit 通过。用户保存白名单后初次仍被拒绝，稍后重试已通过：该确切 Edition 已补推，远端列表/回读、标题/简介一致及复推复用均通过。原运行失败历史保留，发布记录已为 pushed；未重跑采集/中文编辑，未正式发布。证据：`outputs/verification/2026-10-08/wechat-repush-verification.json`。手机视觉验收仍待完成。

2026-10-04 分享标题/简介已从日期+固定口号改为当期新闻要点；保留品牌，日期/刊号仍在正文。新版 Edition `5f1ec8fa-6477-4dbc-a303-87199c9c8f43` 与原稿模块完全相同，标题 55 字符/简介 83 字符，上传/回读/复推复用通过，旧稿保留，正式发布未执行。194 项测试通过；证据为本机 `outputs/verification/2026-10-04/wechat-news-card-verification.json`。

2026-10-04 WebUI 运行 `ec4a4b90` 完成但没有草稿的原因是当时 `auto_push: false`；旧代码将未上传误记为 SUCCESS。已修正为明确的 SKIPPED 与原因，并在实际上传成功时保存草稿回执。已补推该次 Edition `bd621b01-f850-4f9c-817e-efea110ae402`，微信列表/回读/复推复用通过；证据为本机 `outputs/verification/2026-10-04/webui-run-draft-verification.json`。旧运行无回执时界面显示待核对，保留原数据库记录。

公众号接入已有实现；本次完成 T1/T2 修复并跑通真实账号的采集→中文编辑→Edition→预览→草稿上传→回读→复推。手机截图证实主题/分隔列宽偏差，IP 加白后的回读又确认 calc 被删除；当前紧邻序号/主题 + 背景细线版已上传、回读和复推通过，手机/删除验收仍待完成。2026-10-04 经用户确认已开启自动上传草稿（auto_push: true），正式发布仍关闭（publish_mode: draft），T3 的采集健康度与续跑输入绑定已于2026-10-30修复，required Source仍待实现。

| 能力 | 当前实现与证据 | 尚待验收 |
| --- | --- | --- |
| 内容生产 | Phase 1～16、A/B 实验、14 节点流水线；本次两源真实采集 23 条，生成 23 Story、4 条中文稿与 1 Edition | 连续 7～14 天影子运行与质量验收 |
| 公众号草稿 | IP 已加白；最新「截图对照复核」无表格/calc，紧邻分类、背景细线及中心遮罩回读/复推通过；184 项测试通过 | 最新版手机显示核验、远端测试草稿删除 |
| 人工正式发布 | 按官方状态修复并覆盖终态、超时、恢复与不确定提交；默认 draft 闸门拒绝执行 | 真实正式发布未执行，不能据草稿测试宣称已验收 |
| 本地控制台 | 49 操作能力、14 节点、队列/RBAC/SSE/审计；CLI/Web/run 共用草稿业务实现 | 本次真实草稿操作通过服务层执行，未逐个点击 UI |
| 自动触发 | CLI 可供外部调度器调用；daily_run_at 只是配置值 | 无内置定时器；未新增系统调度任务 |
| 全自动正式发布、消息群发、多账号、音视频 | 未实现 | 保留 Phase 17 决策门 |

CLI 共 52 个业务叶子命令，加 web 启动入口共 53 个；Web 映射 49 个操作能力。

## 真实联调证据

为隔离历史数据，本次使用 `outputs/verification/2026-10-03/live-validation.db`，没有将测试数据合入默认业务数据库。该目录不入 Git，密钥只由本地 .env 加载。

- 30 小时时间窗，Inter Official 成功采集 3 条、FCInterNews 20 条；14 阶段执行结果 success。微信末节点因 auto_push: false 跳过，随后人工调用共同业务层推送。
- 初版 Edition：667d9c10-f6c1-4ac8-b637-ce6a9f48ceca；修正版 Edition：fb3cf426-af79-48b0-b368-ed3f8264b00a（新 as_of 快照，modules 内容一致）；4 条入选中文稿，标题/来源链接可在预览中核查。其余 19 条未被选入中文编辑，不能把原始采集数视为可发布稿数。
- 草稿标题：【联调测试·请勿发布】梅阿查来信 · 2026.10.03 · VOL. TEST-1003。
- 首轮草稿箱总数从 2 到 3，样式修正版后为 4；原有两篇与异常测试草稿全部保留；回读中文标题/正文通过；相同内容复推返回原 ID，draft/add 调用数为 1。
- 账号负责人报告手机预览有问题，原异常测试草稿保留。检查确认 4 张正文图片已转微信图床且 HTTP 200；修复 API 未共用安全样式及 rgba 嵌套括号处理，新建「联调修正版·请勿发布」对照草稿，事实/来源模块保持相同。具体手机异常位置与修正版复核仍待反馈。未执行 freepublish/submit，未向订阅者群发；手机排版和远端删除未据 API 回读推断为通过。
- 脱敏记录：pipeline-summary.json、wechat-verification.json、wechat-safe-verification.json；执行报告和 HTML 在该目录的 pipeline/2026-10-03/inter/ 下。默认数据库联调前备份为 before-live-validation.db。
- 167 项离线测试通过；Ruff/格式/mypy/pre-commit、配置校验和前端 lint/构建/测试通过（保留一条 Starlette httpx 弃用提示）。

## 已关闭的缺口（T1/T2）

1. 同 Edition 的内容/元数据/封面与账号指纹相同则复用草稿；内容或账号变化拒绝覆盖旧记录。测试同时断言远端新增与素材上传次数，不只检查本地唯一行。
2. draft/add 前持久化 push_uncertain 意图，成功后写 pushed；连接中断或远端成功而本地提交失败时禁止盲重试。明确业务拒绝记 failed。暂未提供自动对账命令，人工核对远端结果后才能处理本地记录。
3. dry-run 回滚数据库、产物隔离到 outputs/dry-run/<run-id>/，完全跳过微信；仍调用采集 HTTP 与编辑模型。释放锁检查所属 run_id，避免回滚后删除旧锁。
4. 发布查询按[微信官方文档](https://developers.weixin.qq.com/doc/service/api/public/api_freepublish_get.html)处理 0～6；仅 0 成功，1 轮询，2～6 失败。publishing 按原 publish_id 恢复，提交响应不确定为 publish_unknown，禁止重复提交。
5. 删除草稿后本地同步 deleted 并保留旧 ID 审计；发布中/已发布禁止删除。HTTP 查询凭据日志脱敏，网络异常不记录带密钥的 URL。

## 当前样式复核：v4（2026-10-04）

用户反馈 v3 显示仍不符合预期。全量对比确认测试字样/长编号改变内文头部、斜纹/渐隐/信封渐变丢失、次要正文统一 16px、负边距替代布局偏离参考。已新增默认 v4：恢复显式无边框表格、固定宽度中心，装饰 PNG 转微信图床，字号 `typography` 和外部 `draft_title_prefix` 配置化，原 Demo/v2/v3 保留。详见 [样式全量对比](wechat-style-comparison.md)。

同内容对照使用 Demo 原有 10 条稿件，标题/段落/来源一致；真实草稿沿用此前 4 条新闻模块。初轮标题「【v2全量复核·请勿发布】梅阿查来信 · 2026.10.03 · VOL. 001」，Edition `d3e6dda7-ce40-4ed4-93c3-5427fff04b6b`，操作前 5 篇、后 6 篇，此轮稿件保留。回读内文 h1 是“梅阿查来信”，9 张布局表格均无边框，18 个图片元素复用 12 个微信 URL（8 种装饰 + 4 张新闻图片），15.4px 次要正文保留；重复推送复用 ID。微信把 src 改为 data-src，且外部 a/href 被移除，来源框名称仍在，原始 URL 留在 Edition 证据链。未执行正式发布。

此前背景/对齐轮将 Demo body 米色迁到正文外层，6px 米色侧边 + 16px 白底内边距保持 22px 阅读起点，新闻区显式白底；主题/标题/来源左对齐，来源 span 保留蓝色。对应草稿「【背景对齐复核·请勿发布】梅阿查来信 · 2026.10.03 · VOL. 001」，Edition `f9cac417-2b07-481b-97b1-9efc4833f8d4`，操作前 6 篇、后 7 篇，已有草稿保留。背景/来源颜色回读与复推通过；43 项相关测试通过。

最新 6 张截图（含 1080×17334 手机长图）确认分类偏中、双星留白过大、斜纹变薄、末条多星号；用户纠正为“靠左，与序号靠近”。IP 加白后续用 Edition `98d2ef63-dad7-47eb-8815-cfa89bf29319` 上传，回读发现 calc 宽度被移除，该稿保留排查。当前 v4 无表格/calc：序号/主题紧邻 10px，整行背景 PNG 细线 + 128px/46px 中心遮罩，斜纹限制 min/max-height；article divider 标记仅在前 N-1 条显示，旧模板不带标记时兼容。src/style url() 仅读取模板内 PNG/JPEG，hash 进入指纹，单条使用 5 种装饰、多条 6 种。

最新 Edition `80ca4574-9103-4b48-82c8-8462d734cb64` 与此前 4 条事实模块一致，草稿为「【截图对照复核·请勿发布】梅阿查来信 · 2026.10.03 · VOL. 001」。背景微信 URL、100% 1px/居中/no-repeat、128px/46px 遮罩、紧邻分类与斜纹高度均回读保留，末条无分隔；8 个 img URL + 2 个复用背景 URL，布局表格为 0。最后一次复推前后草稿总数均为 9，已有草稿保留，无正式发布。184 项测试、Ruff/格式/mypy、同内容校验通过。

初轮证据为 `outputs/verification/2026-10-04/wechat-v4-verification.json` / `remote-draft-v4-reference.html`；背景版证据为 `wechat-v4-layout-verification.json` / `remote-draft-v4-layout.html`。最新上传/回读/复推证据为 `wechat-v4-background-verification.json` / `remote-draft-v4-background.html`，截图局部为 `screenshot-comparison/phone-*.png`，同内容对照为 `style-comparison/full-page-comparison.html`。**最新草稿已上传，手机最终视觉仍待验收**；背景线/遮罩、斜纹高度、阴影、微信应用背景、字体、渐隐颜色/素材缩放和来源外链仍为复核项。

## 早期 v3 结构修复（历史，已由 v4 替代默认入口）

账号负责人提供的截图显示：新闻序号/标签以及摘要和新闻间隔被渲染为全宽表格网格，序号圆框与细线不符合 v2 设计。只去除渐变不足以处理这种结构差异。

- 保留 v2 原始模板和演示，新增 v3 微信兼容模板并切换 config/wechat.yaml 与模型默认路径。
- 圆形序号改为带显式尺寸/行高/金边的非空 inline-block span，标签紧邻同排；去掉装饰 table/td。
- TODAY'S MAIL、蓝线—双金星—黑线与页脚双色线用非空 span 的 border-top，避开空 div 丢样式和默认表格边框。
- 「样式核对版·请勿发布」草稿使用同一批新闻模块，新 as_of 快照；保留此前异常和对照草稿，正式发布继续关闭。
- 样式核对版 Edition：277ed74f-b42a-4e80-b7b3-fc8458a8364e；草稿箱从 4 到 5，此前全部草稿保留。回读包含 4 个带圆框 CSS 的序号、4 个同排标签、12 条 border-top 细线，table 数为 0；正文/来源模块一致，相同内容复推复用原 ID。
- 微信回读记录见 wechat-style-verification.json；47 项相关测试、Ruff/格式/mypy/pre-commit 和配置校验通过。仍需手机视觉复核，不能据此宣称已通过最终验收。

## 下一步执行任务

2026-10-04 补充：已按用户指定生成 CodeGraph 索引和核心调用图，完整运行/调整机制见 [运行机制与调整指南](onboarding/09-system-operation-and-adjustment-guide.md)，图谱见 [codegraph](codegraph/README.md)。v2 Demo 已确立为视觉基准，v3 进一步对齐固定中心宽度、标签/要点字体和次要标题。新增草稿「【Demo对齐版·请勿发布】梅阿查来信 · 2026.10.03 · VOL. TEST-1003-DEMO」，Edition `a14f7c19-44f3-4b5c-b11a-a57600f32909`；操作前草稿箱有 3 篇，操作后 4 篇，本次已有 3 篇均保留。此数量是新的查询快照，不将此前的 5 篇历史快照当作当前状态。回读保留 128px/46px 固定中心、4 个圆形序号、4 张图片，无装饰表格/渐变/阴影，相同内容复推复用 ID；新闻模块与此前样式核对版一致。证据在 `outputs/verification/2026-10-04/wechat-demo-verification.json`；手机视觉复核仍待完成。

本次走读还确认 Story 重建/历史中文编辑范围、全俱乐部分类密度影响 Context、公众号图片/元信息未全冻结以及基础规则中的启发式常量。建议在影子运行中以样本评估后分别立项，不把这些问题伪装成已实现的增量处理或完全重放；2026-10-30已收口本次运行编辑范围、续跑健康度与确切Edition绑定；T3仍余required Source，没有扩展Phase。

| 顺序 | 任务 | 交付与验收条件 |
| --- | --- | --- |
| T1 / P0 | 已完成：dry-run 隔离、草稿防重复创建 | 离线回归与真实复推通过；不确定结果通过人工对账处理 |
| T2 / P0 | 已完成离线修复：人工发布状态/恢复 | 官方状态与恢复覆盖；真实正式发布不属于本次草稿联调 |
| T3 / P1 | 剩余：required Source；续跑健康度、确切Edition绑定已修 | required/optional 与降级语义进入契约；续跑沿用原采集健康度；自动推送绑定本次默认 Profile 的产物；覆盖多 Profile 与失败/续跑组合 |
| T4 / 联调 | API 草稿闭环部分完成，继续手机复核和删除 | 图片/排版/来源链接人工确认；只删除获准的测试草稿，核验本地 deleted 与远端消失；auto_push 已按用户要求开启，T3 缺口仍需收口 |
| T5 / 运行验收 | 外部触发与连续 7～14 天观察 | 固定工作目录/明确环境调用 CLI；每天审阅 SourceRun、Gold Set、事实/来源、排序、人工耗时与推送结果；7 天达标、14 天无系统性回归后决定 MVP 1.0 |

质量目标：重大新闻 Recall ≥90%、严重事实错误为零、无来源可发布事实为零、重复 Story <5%、Daily Job 成功率 ≥95%；见 ROADMAP 与运行手册。单次成功不替代连续验收。

## 默认数据库历史证据（联调前快照）

- 267 NewsItem、267 Story、20 Edition；最新采集 2026-08-25 23:44:27（北京时间）。
- 3 条 publication_records 均为未配置密钥导致的 failed；本次使用隔离数据库，因此没有回写默认库的这些记录。
- 2 条 quality_evaluations（2026-08-10/11），无连续 7～14 天证据。

## 文件清理与其余边界

- 可重建工具缓存、旧 Next/vinext/Wrangler 产物、旧空目录和未引用 SVG 已移出项目；可恢复归档位于 C:/Users/ad/.codex/cleanup/inter-news-new-20261003/。批量删除被工具自动审批拦截，故使用归档，未永久删除或释放磁盘空间。
- 2026-10-04 验证后新增的 Ruff/mypy/pytest 缓存与 src/tests/migrations 的 Python 字节码缓存已再次移出项目，可恢复归档位于 C:/Users/ad/.codex/cleanup/inter-news-new-20261004/，目录内 manifest.json 记录原路径。CodeGraph 索引、数据库和联调产物按用途保留。
- 保留 .env、数据库/WAL/SHM、历史 outputs、Gold Set、.idea、.venv、node_modules 与可运行 dist；本次联调证据同样保留且不入 Git。
- required Source尚未建模；2026-10-30起续跑继承确切采集输入与原健康度，自动推送绑定本次Edition，缺少绑定的旧运行拒绝续跑。自动草稿保持开启，正式发布保持draft。
- report/cards 重复渲染尚未收口；排序/转会概率/可靠度仍需标注与 Outcome 样本；LLM 校准只提案，模板不得新增事实。
