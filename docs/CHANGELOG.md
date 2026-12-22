# 变更日志

## Unreleased

- 2026-12-22 开启草稿优先。审稿契约 16 按材料和修改建议的实际长度拆批，支持最多四个备用连接。自动修订无法完成时仅建待复核稿，程序禁止正式发布。记录缺图并按实际上传内容验收。见 [ADR-0032](adr/0032-draft-first.md)。

- 2026-12-22 审稿契约 15 按修订编号反馈上下文重复，二次确认仍重复时只拒绝该项，保留原问题及严重程度。见 [ADR-0031](adr/0031-repeated-copyedit.md)。

- 2026-12-21 公众号审稿 v5 强化原文引用校验反馈，连续校验失败时拆批。主备切换保留已复核批次，备用失败后可回主审一次。见 [ADR-0030](adr/0030-review-batch-recovery.md)。

- 2026-12-19 按实际入选新闻分配原站多图，记录同图归属、重复段落与回填跳过原因。中文编辑 v9、公众号审稿 v4 增加判罚稿和采访问答校验，审稿契约 13 检查修订拼接重复与缺乏原文依据的赛果。见 [ADR-0029](adr/0029-editorial-recurrence.md)。

- 2026-12-17 蓝黑往事可在本地校样展示暂未核准发布的素材，支持自制插画仅在素材档案保存制作署名。详见[图文校样](stories/README.md)。

- 2026-12-16 修复事件合写遗漏俱乐部主体规则的问题；归并稿沿用配置中的主体规则、原文索引和严格校验，范围不通过时停止冻结。中文编辑重试附上校验错误以纠正结构，无效结果不会放行。

- 2026-12-14 事件选稿的集合校验报告具体缺失、重复和虚构 ID，重试同时提供合法 ID 清单和上次无效计划，继续禁止漏稿后组稿或推送。今早采集与中文编辑成功，组稿失败后可从 report 恢复，参见运行手册。

- 2026-12-13 蓝黑往事增加图文校样、段落插图、档案图和示意图说明、章内引注与核稿旁白检查。整稿可按原证据修订并在本地预览，未通过语义复审的校样不能批准。详见[使用说明](stories/README.md)。

- 2026-12-13 新增[蓝黑往事独立 CLI](stories/README.md)，支持专题证据、分章写作、V2 排版、版本恢复和人工审核。沿用现有依赖，无数据库迁移或新闻投递变更。

- 2026-12-12 按用户决定取消赛前分析模块，比赛数据分析另建系统。撤销当天未合入 main 的数据池和 Web 试编实现，移除实验及测试临时文件，清理可重建缓存。历史研究、科莫试稿、运行库及新闻业务保留。详见[清理记录](operations/2026-12-12-prematch-cancellation.md)。

- 2026-12-12 整理[公众号栏目与首月选题](design/wechat-columns.md)，对照四个品牌栏目和近期 14 份综合版，补充蓝黑故事、高光时刻等栏目的资料、排期、采编工作单与七份可切换的本地样刊。仅供人工试编，未改变生产采集、日报、微信模板或投递逻辑。

- 2026-12-12 按用户明确指令接入并启用 Football Italia 国米 RSS：通用适配器读取 Feed 内完整正文、作者和封面候选，清理 HTML 并保留段落；沿用原文链接、GUID、时间窗与幂等入库。评分规则版本 3 将其作为 0.60 的限定媒体候选，继续主体过滤、去重与冲突守卫。信源档案保留站方许可核查及用户非商用、注明来源的接入决定，两者不混同，无新迁移或正式发布能力变更。

- 2026-12-12 修复国米官网列表可选的 page/nowTrending/articlesCollection 为空时中断采集的问题，保留正常新闻列表与详情采集并补充空值回归。核查 Football Italia 国米 RSS 技术可达，但现有网页配置无适配器，robots 所引许可未确认覆盖本项目用途，保持停用并新增信源 Dossier。

- 2026-12-09 修复 Windows 启动器在控制台已运行时重复点击仍报端口不可用的问题：直接核对本地健康和能力接口，识别成功后复用现有服务；回环识别绕过系统代理，不结束其他占用进程。补充首次安装前端依赖的等待提示及启动回归测试。

- 2026-12-08 将已验证的开发提交快进合入本地 main，确立 main 日常运行基线及 codex 短期功能、修复、文档和实验分支约定；保留旧分支，补充分支合入与运行版本核对说明。没有业务代码、数据库或正式发布模式变更。

- 2026-12-05 完善草稿无人值守恢复：共享推送入口持久化有限次数的延迟补推；上传断连后完整分页对账，两次缺失确认后才重传；远端正文及图片回读验收后才标记送达。增加可配置的备用审稿模型、全局恢复/故障提示和补推事件详情。复用原队列与检查点，无新迁移，见 ADR-0027。

- 2026-12-05 修复默认模型用于修订确认时，JSON 模式提示词缺少 JSON 字样被接口拒绝的问题；所有审稿调用统一声明 JSON 输出，空响应及无效/不完整 JSON 自动重试一次。修订确认失败后继续消费已保存且仍匹配当前内容的审核意见，不因重新审核漏报而丢失已知错误。分享字段局部替换若重复未修改的上下文，附反馈重新确认，防止修订引入新的摘要重复。

- 2026-12-02 修复审核三轮后仍因非阻断建议停止推送的问题；已按原文独立确认的修订直接收口上传，支持删除摘要重复片段。持久化修订检查点，网络/IP错误后复用完成稿；运行详情显示后续补推回执并保留原失败历史。

- 2026-11-29 修复自动审稿只处理正文修辞的问题。标题、队名、信源归属等有原文依据的错误直接自动修订，整期复审后推送；保留每轮结果及实际修改，原稿不覆盖。

- 部分信源采集失败时，成功采集的稿件继续组稿、审核和上传公众号草稿，保留失败原因及运行降级状态。

- 模型 API 页面展示模型上下文和单次请求输出上限，按 Gemini Hydrogen 及 DeepSeek 接口能力校验，并支持单独保存默认模型输出预算。

- 模型 API 页面新增「重启 Web 服务」。从项目根目录重新加载 `.env`，等待新进程就绪后刷新密钥状态。正在执行的队列操作须完成后再重启。

- 公众号审稿模式新增「自动修订表达后推送」。通过复核的正文局部修订进入公众号草稿，保留审稿结果、修改前后及原因，原 Edition 可追溯。

- 2026-11-24 国米官网相册的照片描述独立于新闻正文，训练相册按顺序选取最多三张非重复素材，保留原始图注依据。公众号可在逐张配图下展示简洁图注，审核可对照原始图注。已有具备文内定位的图片继续按原顺序保留。

- 2026-11-24 在公众号新草稿上传前增加大模型审稿。逐篇核对冻结原文和正文，并检查整期分享卡片。严重问题附原文依据并经复核，Web 支持查看问题、重审和分别切换翻译及审稿模型。见 [ADR-0026](adr/0026-wechat-draft-review.md)。

- 2026-11-09 事件选稿将误合组的独立评论、新进展和其他新闻逐篇保留。跨期重复稿仍须逐篇引用历史依据。计划未通过校验时附反馈重试一次，重试失败时停止生成日报和草稿。

- 2026-11-07 中文润色 Prompt v7 默认仅显示北京时间，确需补充当地时间时用中文标注。标题、正文和赛前直播均按当地时区换算并核对跨日日期与星期。

- 2026-11-07 修复报告阶段选稿请求因重复发送外文与快照字段而超限。保留每篇完整中文稿、全部合格候选和历史对照，原文及证据仍可通过快照追溯。失败批次已通过离线保全回放。

- 2026-11-05 新增跨期事件选稿：同场战报与同一采访的多家转述归并，重要人物采访可单列；对照已推稿排除纯回顾，保护提名等新进展，完整记录分组/排除/历史依据。FCInterNews采集作者、身份与栏目，polish v6要求评论先交代平台、署名和篇名。新快照冻结选稿，旧稿保留，无新迁移。本地今日修订预览9条，未上传；见[ADR-0025](adr/0025-event-coverage-and-byline.md)。

- 2026-11-04 增加可独立触发的 P0 赛前试稿入口 `python -m club_news.prematch`。从人工核实的本地快照计算北京时间、近况和开球间隔，输出带来源的 Markdown。首场为国米对科莫，正式接入按 [ADR-0024](adr/0024-prematch-local-pilot.md) 与分期方案推进。

- 2026-11-01 修复同链接同原站 ID 更新后仍使用旧正文：追加不可变 NewsItem 修订并绑定实际输入，聚类排除旧版，重复内容幂等复用；纯刷新日期不能绕过正文时间窗，官网详情日期二次检查。polish Prompt v5 排除媒体自身频道订阅/导流推广。已推内容以新快照/Edition 修订，旧稿保留，无新迁移。最新22条修订为21条，Edition `11e65bde-7581-47b7-9c72-0c696f97ccb6` 上传与远端103段正文/图片位置、复推复用验证通过，原稿保留、未正式发布；245项Python与前端2项测试通过。见 [ADR-0023](adr/0023-source-content-revisions.md)。

- 2026-10-31 主体范围与正文图集: 启用 `editorial.primary_subject_only`, 综合Profile v3、polish Prompt v4; 以俱乐部为主体并保留明确外租关系的表现报道, 记录准入/拒绝理由和原文证据, 未审核阻止自动推送。官网正文图集随快照/Edition冻结, 按唯一日期段落插图, 必需图片上传失败不建稿。最新24条修订为17条, 新草稿回读17标题/77段/10张德比照片及图片位置通过; 原稿保留、复推复用、无正式发布。见[ADR-0022](adr/0022-club-scope-and-body-media.md)及本机 `outputs/verification/2026-10-31/scope-and-gallery/`。回归中同时修复可靠度快照创建时间并列时择旧的问题, 增加窗口结束时间作并列排序并固定测试并列时间。无新迁移。


- 2026-10-30 内容一致性修复：完整run按本次实际抓取集合绑定编辑/日报/快照/确切Edition，续跑继承原采集健康度（旧记录无绑定或配置变化时拒绝）。综合Profile v2列全栏目、合格候选不限量并校验漏配；新增逐条selection/coverage审计。聚类v2采用24小时跨度、0.90阈值且禁止同源异URL模糊合并；FCInterNews以0.60限定报道入候选，未知/冲突继续HOLD，不增加独立origin。详见[ADR-0021](adr/0021-content-selection-consistency.md)。required Source、Context历史密度和Story稳定ID仍待实现。

- 2026-10-29 新增赛前分析研究报告、分阶段上线规格与人工采编工作单：覆盖18个分析面、数据来源/价格/许可核查、指标口径、时点证据、人工审核与复盘。基于CodeGraph确认现有比赛身份包含开球时间等接入缺口，列出P1～P5与PM-01～10待实施任务。本轮仅文档与研究产物，无业务代码、Schema、Provider、自动任务或发布配置变更。

- 2026-10-28 按用户要求取消公众号分享标题/简介中自动添加的【据单一来源】【传闻】等后台确定性标签，保留 Edition/后台标记以及新闻文字原有的报道归属和不确定措辞；旧 confirmed_labels 配置兼容保留，不再控制对外标签。当前草稿以独立版本修正，保留历史稿件。

- 2026-10-28 中文编辑 Prompt 注册版本升级3：标题中的比赛时间明确使用北京时间及换算后的日期，正文北京时间优先、可括注意大利当地时间，关联直播时间与跨日星期同步处理。修订当日威尼斯前瞻使用北京时间10月29日01:30（意大利当地时间10月28日18:30 CET）；原草稿保留，使用独立快照/Edition推送修正版。

- 2026-10-27 逐篇审校最新15条草稿，定位到 AI 输入每篇3,000字符硬截断、采访后半部遗漏、单换行被微信正文合并及时间/术语问题。移除静默截断，完整材料超过30,000字符时明确报错；真实后端拒绝空字段，OpenAI 兼容后端验证正常终止；`polish.zh.v1` 注册版本升级2，增加球迷刊物导语、分段、采访归属、体裁、删节与冲突/时区规则。微信渲染保留单换行；211项 Python 回归及 Ruff/格式/mypy/pre-commit 通过，无新迁移。实际优化稿以独立快照/Edition生成，保留旧稿、来源、栏目顺序及事实关系，人工改写逐篇留审计；真实账号回读结果见本地 outputs/verification/2026-10-27/editorial-review/。

- 2026-10-11 新增 Windows WebUI 启动入口 `start-webui.cmd` / `start-webui.ps1`：自动定位项目、检查依赖与端口、按锁文件准备环境并构建前端，支持指定端口、禁止打开浏览器、跳过构建和仅准备环境；失败保留双击窗口以查看错误。已验证跨目录启动、前端构建、隔离数据库的健康接口/首页和端口冲突提示；测试服务已关闭。

- 2026-10-10 按用户优先级增强内容工作台：所选日期的排序贡献/强规则与人工历史、提升/降权/隐藏/换栏目/恢复自动、重算和原输入快照的独立调整版；修复旧人工动作抢占、change-module 命名与表单预填/参数覆盖，并保护 HOLD 资格。reset 不删除审计，旧 Edition 与草稿保留；206 项 Python、前端 lint/build/2 项测试通过，无新迁移。新增编辑工作台产品计划，明确分组采集、社交来源、球迷刊物 Prompt 评测、网页配置治理均为后续切片；真人页面操作仍待验收。

- 2026-10-10 白名单后旧草稿回执远端返回 40007，完整列表确认该 ID 不存在。保留原 Edition/发布记录，以原快照和独立版本生成 443c7c24（模块严格一致）并补推成功，标题/简介/正文、列表、复推复用及旧远端草稿保留验证通过；不推断旧稿消失原因，未重跑采集/翻译或正式发布。

- 2026-10-10 修复 WebUI 公众号草稿页遗漏数据加载：进入页面按 club/date 并发请求发布记录与 Edition；刷新/连接重试同时更新当前页面和总览，失败草稿记录可见并可补推。前端 lint/build/test 通过，真实本地 API 返回当天失败记录；因 Computer Use 浏览器地址校验被阻止，未声称 UI 点击验收通过。当天稿件补推仍受微信 40164 白名单拒绝限制，无新增 Schema 或正式发布。

- 2026-10-08 修复封面上传吞掉微信 API 错误：40164/凭据/权限等拒绝直接传播并保留失败审计，不再误报“没有可用的封面图片”；图片下载失败的候选回退保留。白名单生效后已补推 a4d049cd 的确切 Edition 7d5d68ce，微信列表/回读、标题/简介及复推复用验证通过，不重跑采集/翻译、不改原运行失败历史、不正式发布；197 项测试与 Ruff/格式/mypy/pre-commit 通过，无新迁移。

- 2026-10-04 公众号分享标题/简介改用当期 Edition 新闻要点：保留品牌，标题突出前两条重点，简介覆盖前三条，日期/刊号默认只留在正文；card 参数控制日期、数量、长度和确认标签。保留单一来源/传闻限定、去重、按要点缩短；简介进入预览/推送结果与审计，不再使用固定口号。原稿保留，新版 card-v1 Edition 与原模块完全一致，微信元数据回读/复推复用通过，194 项测试通过，无新迁移或正式发布。

- 2026-10-04 修复流水线微信节点未上传却显示 SUCCESS：关闭推送、关闭接入、缺少密钥、预演及采集失败时记 SKIPPED 与原因；执行报告按真实结果计算 wechat_skipped；成功上传保存草稿回执。WebUI 展示跳过原因，旧成功记录无回执时显示待核对。用户确认开启 auto_push，仅上传草稿，publish_mode 仍为 draft；补推 WebUI 运行 ec4a4b90 的确切 Edition bd621b01，远端列表/回读/复推复用通过。188 项测试、Ruff/格式/mypy 和前端 lint/build/test 通过，复用既有 SKIPPED 状态，无 Schema 迁移。

- 2026-10-04 根据用户 Demo 截图和手机长图修正 v4：分类向左紧邻序号 10px，移除导致列宽偏差的表格；IP 加白后发现微信删除 calc，改为整行背景 PNG 细线 + 128px/46px 中心遮罩，src/style url() 均受素材目录/格式/hash 约束。斜纹限制 min/max-height，article divider 标记使末条无星号分隔；旧模板兼容，事实不变。184 项测试及 Ruff/格式/mypy 通过。「截图对照复核·请勿发布」上传/回读/复推通过，原稿保留，手机待复核，无正式发布或新迁移。

- 2026-10-04 继续校准 v4 背景和对齐：Demo 的 body 米色迁入公众号正文外层，6px 侧边 + 16px 白底内边距维持 22px 阅读起点；新闻区显式白底。主题首列固定 46px，标签/标题/元信息/来源明确左对齐，来源内层 span 保留蓝色。新增「背景对齐复核·请勿发布」草稿，背景/对齐/颜色回读及复推通过，已有草稿保留；43 项相关测试通过，手机待复核。无新模板版本、业务代码、迁移或正式发布。

- 2026-10-04 公众号样式全量复核：以未改动的 v2 Demo 和同一批 10 条新闻生成左右对照，补齐测试头部换行、斜纹/渐隐/信封丢失、正文 16/15.4px 分档和负边距布局差异。新增默认 v4、显式无边框/固定布局表格、8 种装饰素材和安全的模板素材解析/上传；素材 hash 参与防重复，装饰失败停止建稿。新增 `draft_title_prefix` 与 `typography` 配置，无迁移；175 项测试通过。真实「v2全量复核·请勿发布」草稿上传/回读/复推通过，原稿保留，手机视觉验收仍待完成。

- 2026-10-04 按用户要求生成 CodeGraph 本地索引（162 文件、2340 节点、7061 关系），导出完整 JSON 与实际核心调用图；索引/联调数据排除 Git。新增运行机制与调整指南，解释 14 节点、数据对象、选择/排序/渲染分工、时间窗/续跑/重建的现存边界，同步入门文档中的草稿联调、发布恢复与正式发布/消息群发口径。
- 2026-10-04 明确 v2 Demo 为公众号视觉基准：v3 兼容模板对齐 128px TODAY'S MAIL、46px 双星中心、标签 line-height:1 和摘要要点 12px/1.7；次要标题最低 20px。保留无装饰 table 结构和原 Demo。新增「Demo对齐版·请勿发布」草稿，内容模块一致、回读结构与相同内容复推通过；保留本次已有草稿，手机视觉验收仍待完成。无新迁移、自动推送或正式发布。

- 2026-10-03 根据微信手机/编辑器截图校准模板：保留 v2 原稿与演示作参照，新增 v3 微信兼容模板并更新默认配置。装饰表格改为 inline-block span，序号恢复 36px 金边圆框与同排标签；摘要 TODAY'S MAIL、新闻蓝线/双金星/黑线、页脚双色细线用非空 span 的 border-top 绘制，避免编辑器套入全宽网格和裁剪空 div。事实模块与来源不变，新增「样式核对版·请勿发布」测试草稿供手机复核，保留此前异常/对照草稿；不正式发布。

- 2026-10-03 公众号联调与可靠性修复：同内容/同账号复推复用草稿；新增前持久化 push_uncertain 防止结果不确定时重复创建；删除同步 deleted。run dry-run 隔离输出、回滚数据库并跳过微信，释放锁校验 run_id。按微信官方状态修复 freepublish 轮询，沿 publish_id 恢复查询，提交响应未知时阻止重复 submit；HTTP 凭据 URL 日志/异常脱敏。API 推送与安全 HTML 预览共用样式转换，修正 rgba 嵌套括号，保留正文与来源链接。真实双源采集 23 条并生成 Edition，测试草稿上传/回读/复推通过；账号负责人报告手机异常，保留原草稿及样式修正版供对照，尚不能宣称手机端验收通过。auto_push=false、publish_mode=draft；无正式发布、新调度或 Schema 迁移。

- 2026-10-03 前一轮项目核查与清理（修复前快照）：同步 README/ROADMAP/AGENTS、架构、设计、ADR、运行手册与 onboarding 中公众号草稿/人工发布及采集失败传播状态；`docs/project-status.md` 记录默认数据库证据、真实账号尚未联通和 T1～T5 验收任务。额外离线检查发现远端草稿重复创建、dry-run 微信副作用、发布状态 `0` 误解析与恢复缺口，列为待修，未修改业务实现。可重建工具缓存、旧前端生成/空目录和未引用 SVG 已移出项目并可恢复归档，保留凭据、业务数据库/WAL、历史产物与评测数据；移除 Ruff 配置中过期的历史文档排除项。
- 采集失败传播与发布降级（关闭 Phase 10 主要缺口）：`run` 内联采集 all-failed 时流水线在 `collect` 后终止、Job 记 `FAILED`；partial 失败 Job 记 `PARTIAL_SUCCESS`，`wechat` 末节点检测到本次运行有信源失败时自动跳过推送并在执行报告标注降级原因（人工 `wechat push` 不受限）；`auto_push` 开启但未配置密钥时改为静默跳过（对齐 ADR-0018 文档行为，此前会抛错记 Job FAILED）。`StageOutcome`/执行报告新增 `degraded/degraded_reason`。仍待实现：required Source 单独识别与 `DEGRADED` 状态。
- 根目录历史文档《国际米兰每日新闻自动生产系统 MVP 技术设计.md》移入 `docs/design/inter-news-mvp-technical-design.md`，并更新引用与 pre-commit 排除规则。
- 修复发布失败审计丢失：`wechat push`/`wechat publish` 在 CLI 与 Web 操作队列中失败时，`publication_records` 的 `failed/publish_failed` 记录此前会随事务回滚丢失；现在失败路径先提交审计再抛出错误（新增服务层回归测试）。
- 新增微信公众号正式群发（人工触发，ADR-0020）：`WechatClient` 接入 `freepublish/submit|get`；新增 `club-news wechat publish <edition-id>` 与 Web 能力 `wechat.publish`（能力映射 48→49），要求 Edition 已推草稿、已发布不可重复群发；`config/wechat.yaml` 新增 `publish_mode`（默认 `draft` 拒绝群发，人工改为 `manual` 才放行）与轮询参数；`publication_records.status` 扩展 `publishing/published/publish_failed`，文章 URL 写 `external_url`、`publish_id` 入 `payload`，无新迁移；流水线 `wechat` 节点仍只推草稿、永不自动群发。
- 新增微信公众号草稿箱对接：`config/wechat.yaml`（密钥只引用环境变量 `WECHAT_APP_ID`/`WECHAT_APP_SECRET`）、`club-news wechat preview|push|list|get|delete` 与 Web 控制台 `wechat.preview/push/list/delete`；`wechat/` 梅阿查信使模板确定性渲染 Edition，官方 API 上传图文/封面并新增/查询/删除草稿（只进草稿箱、不自动发布）；迁移 `0020` 新增 `publication_records` 幂等记录发布审计。
- `run` 流水线在 `cards` 后新增 `wechat` 末节点：`config/wechat.yaml` 的 `auto_push: true` 时，`report` 阶段兼容产出默认 Edition 并自动推送；管理控制台新增“公众号草稿”页面（`GET /api/v1/publications`，支持预览/推送/删除草稿）。
- 公众号草稿内容优化：
  - `compose`/`run` 支持 `--since-hours` 采集时间窗，Edition 与公众号草稿只纳入窗口内采集的 Story（与日报一致），不再混入窗口外旧闻。
  - 比赛日（post_match/matchday 生效）：比赛结果优先作头条，比赛中心/发布会/采访模块排在转会等模块之前；比赛类模块内部按“结果→事件/进球→球员反应→发布会→名宿/媒体言论”叙事阶段+原文发布时间排序。
  - 头条条目不再于来源模块重复出现（修复同一新闻在头条与正文模块重复的问题）。
  - 分类修正：转会/伤病/青训正文级弱信号词收紧（contract/deal/fee/agent/out/return/youth 等仅限标题），官方续约归官宣速递，标题“发言者：引语”模式归发布会/采访，历史/里程碑词补充（父子/父女等）。
  - 中文润色：提示词加入时间与时区规则（当地时间+北京时间换算）与球员通行译名词表，人名不再随意音译。
- 新增 `docs/INDEX.md` 文档索引（按读者/用途分组），README 增加文档入口链接。
- 新增编辑策略校准：`calibrate collect`（确定性采集人工纠偏信号与待完善的名宿/媒体言论）与 `calibrate propose`（LLM 生成调整提案，确定性校验，**不自动改配置**；review 后手工改 YAML 或转 `experiment --override` 做 A/B 再裁决写回）。 ADR-0019。
- 日报时间窗：`run`/`report` 只纳入采集时间落在 `--since-hours`（默认 `app.job.lookback_hours`）窗口内的 Story，各栏目内按新闻原始发布时间倒序排列。
- 内容工作台 Story 列表新增原始发布时间与采集时间，按原文发布时间倒序（无发布时间时按采集时间倒序兜底）。
- 信源视图在来源卡片展示最新一次健康检测时间（`source_health_snapshots.created_at`），无快照时显示“暂无快照”。
- 内容工作台列表布局优化：加宽列表列、标题两行截断、元信息自动换行、取消选中态横向溢出；Story 行展示翻译状态。
- Story 列表默认只显示可发布 Story，新增过滤条件（全部/可发布/已翻译/未发布，`GET /api/v1/stories?scope=`）；发布层级与翻译状态用颜色徽标区分。
- 信源页新增「测试」（`source.test` 单次真实抓取不落库）与「生成健康快照」（`health.compute`）按钮；操作提交后自动刷新当前页数据。

## 0.11.0（2026-08-13）

- 集成本地 Web 管理控制台：React 19 + TypeScript + Vite SPA，由 `club-news web` 与 FastAPI 同源托管，默认只监听回环地址。
- 映射原有 44 个 CLI 叶子能力和 13 个流水线节点；提供总览、运行/节点契约、Story→Fact→Evidence、Edition/Artifact、信源、转会、比赛、质量/实验、配置与操作队列视图。
- 迁移 `0019` 新增 `operation_requests/operation_events/audit_events`；单 Worker 持久化队列支持幂等键、重启恢复、RBAC、SSE 事件和操作审计。
- Artifact 只能按数据库 ID 并在 `outputs` 根目录内解析；配置展示脱敏且只读，修复 `min_shared_tokens/max_tokens` 被宽泛 token 规则误脱敏的问题。
- `run` 的 progress、cards 和 execution report 输出路径改用 `club_id`，移除 `inter` 硬编码且保持 Inter 现有路径兼容。
- Phase 17 未进入实施；required Source/DEGRADED、dry-run 文件副作用和 report/cards 重复渲染仍保留为 Phase 10 已知边界。

## 0.10.1（2026-08-11）

- 实验模式自动对比报告：`experiment run` 自动生成 `outputs/<date>/<club>/experiments/<id>/comparison.md`；`experiment report` 可随时重新生成。
- 报告含：实验/快照/覆盖参数、双方 Edition 与规则版本、模块数与条目数、头条对比、逐模块“仅 variant/仅 base/顺序变化”差异，以及人工裁决勾选表单。
- 版本升至 `0.10.1`；测试 114→116（新增对比差异识别与报告生成测试）；Ruff/mypy/pre-commit 全绿。

## 0.10.0（2026-08-11）

- 首个自我进化能力：A/B 权重实验模式（迁移 `0018` `experiment_runs`）。
- `club-news experiment run --override "ranking.weights.base_importance=0.30,..."`：同一输入快照产出 base/variant 两份 Edition，规则版本并存、可回放对比。
- `club-news experiment list / decide [--write-back]`：人工裁决胜者；`--write-back` 将胜者权重写回 `config/ranking.yaml`（原文件备份 `.bak-<id>`，不自动提交）。
- 参数覆盖机制 `apply_param_overrides`：点分路径覆盖、覆盖后重新校验、不修改原配置；支持数值/布尔。
- 版本升至 `0.10.0`；测试 111→114（新增 3 个实验模式测试）；Ruff/mypy/pre-commit 全绿。

## 0.9.0（2026-08-11）

- Phase 16 完成：迁移 `0017` 新增 `fixtures/lineups/player_appearances/squad_memberships/national_team_callups`；`config/match.yaml`。
- `club-news match add-fixture|add-lineup|add-callup|add-squad|list`：赛程/名单/征召幂等写入，赛程修订不产生重复。
- Context 赛程驱动：开球前/进行中/完赛分别触发 pre_match/matchday/post_match；国脚征召触发 international_break。
- 国脚模块只包含 `squad_memberships` 有效成员；阵容/出场带来源 URL 可追溯。
- 版本升至 `0.9.0`；测试 107→111（新增 4 个 Phase 16 测试）；Ruff/mypy/pre-commit 全绿。

## 0.8.0（2026-08-11）

- Phase 15 完成：迁移 `0016` 新增 `source_candidates/source_candidate_evidence/source_health_snapshots/reliability_snapshots`。
- 信源发现：`club-news discovery scan|list|add|approve`；自动扫描只产生候选，审批必须 Dossier，绝不自动启用生产采集。
- 抓取健康度：`club-news health` 按 source_runs 生成成功率/延迟/连续失败/新鲜度快照，与内容可靠度分表。
- 可靠度：`club-news reliability` 按 (subject, topic, claim_type, window) 带先验 Beta 更新；中性 Outcome 不计样本；展示样本量、Wilson 区间与漂移，样本不足显示 insufficient；信誉变化全部可追溯到 Claim Outcome。
- 新增 `config/reliability.yaml`；ADR-0015 转 Accepted；版本升至 `0.8.0`；测试 103→107（新增 4 个 Phase 15 测试）；Ruff/mypy/pre-commit 全绿。

## 0.7.0（2026-08-11）

- 修复 edit 可靠性：OpenAI 兼容后端增加 3 次重试（带/不带 response_format、退避），`_parse_json` 兼容代码围栏与尾注，`ai.yaml max_tokens` 提升到 8192。
- edit 单篇归因：失败不中断整体，失败 Story 标记 `edit_status=error` 并返回失败详情；全部失败时抛聚合错误。
- `run` 流水线接入 Phase 13 阶段：新增 `classify → context → rank`（在 score 之后、edit 之前），解决 Story 重建清空分类/排序的问题；全量 run 现为 13 个节点。
- 分类质量：改为标题优先、正文仅用于强信号类别；转会补充意语关键词（accordo/intesa/offerta/trattativa 等），match 去掉裸 `match` 词。
- Profile 差异化：`EditionProfileConfig.module_capacity` 决定内容模块保留与容量，`transfer-radar` 不再输出 match/academy/player-life 等模块。
- 事实抽取规则扩展：新增转会/伤病/比赛类别规则与同源去重，避免规则叠加产生伪冲突。
- 中文润色模型从 `deepseek-v4-flash` 切换为 `deepseek-chat`（V3 非推理模型）：同 key 可用，JSON 稳定、速度更快；实测 19 篇 54s 全部翻译成功、质量良好。
- 版本升至 `0.7.0`；测试 97→103（新增 edit 归因/重试解析/新规则/Profile 容量测试）；Ruff/mypy/pre-commit 全绿。

## 0.6.0（2026-08-11）

- Phase 14 完成：迁移 `0015` 新增 `transfer_cases/transfer_claims/transfer_claim_evidence/transfer_claim_outcomes/transfer_probability_snapshots`。
- 新增 `config/transfers.yaml`（Claim 关键词、阶段映射、概率模型）与 `club-news transfer / transfer-outcome` 命令。
- 确定性 Claim 抽取：转载按 origin reporter 合并，四篇同一记者只计一个独立 origin；Case 阶段按 rumo→contact→negotiation→bid→agreement→travel_medical→signed→official 演进，负面/外因中止为终态。
- Outcome 人工核验支持八类；`aborted_external`/`changed_after_report` 不进入负面惩罚；无法核验的 Claim 不自动计错。
- 概率快照追加写，保存 feature breakdown、模型版本与证据截止，可回放解释；官宣终态不再输出区间。
- `rank` breakdown 增加转会 Case/阶段/Claim 数引用；真实数据抽取到 Diaby Case（45% [30%–60%]）。
- ADR-0014 转 Accepted；版本升至 `0.6.0`；测试 92→97（新增 5 个 Phase 14 测试）；Ruff/mypy/pre-commit 全绿。

## 0.5.0（2026-08-11）

- Phase 13 完成：迁移 `0014` 新增 `story_classifications/editorial_contexts/rank_decisions/review_actions`。
- 新增 `config/classification.yaml`（类别/球队范围）、`config/contexts.yaml`（10 个可叠加 Context 与信号）、`config/ranking.yaml`（P0～P3/HOLD、八项分项权重、强规则）。
- 新增 `club-news classify/context/rank/review` 命令；`compose` 在存在排序时按内容模块编排（头条守卫禁止低可信传闻进入事实型头条），空模块不输出；无排序时保留旧兼容路径。
- Story 分类按配置关键词与 Source `authority` 角色确定性生成；Context 支持 `--override` 人工覆盖并保留操作者/原因审计。
- 人工 hide/pin/boost/demote/change_module 形成 `review_actions` 并可参与重排；RankDecision 保存分项、权重、强规则命中与规则版本。
- ADR-0013 转 Accepted；版本升至 `0.5.0`；测试 88→92（新增 4 个 Phase 13 测试）；Ruff/mypy/pre-commit 全绿。

## 0.4.0（2026-08-11）

- Phase 11 完成：迁移 `0013` 新增 `input_snapshots` 固定输入快照；`compose` 支持 `--input-snapshot/--as-of/--input-run` 历史重放；Artifact DAG（快照→Edition→Render）与保留清理策略；同日多 Profile 并列；同一身份幂等复用 Edition。
- Phase 12 完成：`config/editorial.yaml` 注册 EditionProfile（`daily-default`、`transfer-radar`）与渲染模板（`daily-clean`、`inter-navy`）；`config/prompts.yaml` 升级为 Prompt 注册表（`polish.zh.v1`）；`compose`/`render` 严格分离，模板只表达不携带事实；渲染清单 `manifest.json`；`report` 保留为旧日报+默认 Edition 兼容入口。
- 官方来源判定从硬编码 `inter_official_news` 改为 Source `authority` 角色；中文润色系统 Prompt 迁入注册表，代码保留回退默认。
- 新增 `club-news snapshots` 命令；版本升至 `0.4.0`；ADR-0012 转 Accepted，新增 Accepted ADR-0016。
- 测试 82→88 个（新增 Phase 11 重放/as_of/多 Profile/DAG 清理与 Phase 12 多模板/Prompt/配置校验测试）；Ruff/mypy 全绿。

## 0.3.1（2026-08-11，文档规划）

- 新增 `docs/design/modular-editorial-platform.md`：详细设计 Stage Artifact、EditionSpec、多 Profile/模板、Context、模块、动态排序、转会 Claim/Outcome、可靠度、Discovery、比赛/国家队数据、音视频、审核与发布。
- 新增 Proposed ADR-0012～0015，明确阶段契约、情境排序、转会可靠度和信源发现审批边界。
- 将 `ROADMAP.md` 的 V1/V2 拆为 Phase 11～17，逐阶段列出前置决策、节点任务、表/配置影响和退出条件。
- 重写 `docs/EVOLUTION_PLAN.md`，调整为“先内容契约与多模板，再情境/情报，最后渠道生产”。
- 同步架构、需求审核、运行手册、评测/Source Dossier 模板、README、AGENTS 和 onboarding；修复迁移版本、edit 阶段及 V0/未实现等过期表述。

## 0.3.0（2026-08-10/11）

- 新增采集进度：`progress.json` 实时写入 + `club-news progress` 查看。
- 新增公众号/视频演进计划：`docs/EVOLUTION_PLAN.md`。
- 新增业务流程图与数据流程图：`docs/architecture.md`。
- 日报输出改为国际米兰黑蓝主题。
- 业务代码补充简洁中文注释。
- 新增 edit 中文编辑/润色环节, 日报补充正文与附加信息(迁移 0011)。
- 中文润色支持多后端: Mock / Codex CLI / OpenAI 兼容 API(DeepSeek/Kimi)。
- 接入 DeepSeek 中文润色（deepseek-v4-flash）并启用完整翻译。
- Phase 11 MVP：StageArtifact DAG 与 EditionSpec（compose/render）。
- Phase 4～10 功能交付：来源追踪、Story、Fact、评分、日报、卡片、编排、评测。

## 0.2.0（2026-08-10）

- Phase 3：版本化规范化、内容 hash、精确去重候选。

## 0.1.0（2026-08-10）

- Phase 1/2：配置、SQLite 迁移、采集框架与 Inter/FCInterNews 适配器。

## 0.0.0（2026-08-10）

- V0：工程初始化、文档与 CI。
