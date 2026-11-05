# ADR-0018：微信公众号草稿箱对接（Phase 17 受控切片）

- 状态：Accepted（已实现，Unreleased，2026-08-23）
- 日期：2026-08-23

## 背景

模板定稿后（`wechat/meazza_post_wechat_template_refine_v2.html`），需要把 Edition 确定性渲染为公众号图文并进入草稿箱，替代纯人工复制。微信官方草稿箱 API（`draft/add`）只对已认证的订阅号/服务号开放，且需要 AppSecret 与 IP 白名单；个人主体/未认证账号无法拿到 AppSecret，仍需保留人工搬运流程。

## 决策

- **草稿箱是当前边界，不自动群发**：只进草稿箱，人工正式发布随后由 ADR-0020 定义并提供代码；定时/全自动正式发布仍待单独决策。
- **密钥不落 YAML**：`config/wechat.yaml` 只引用环境变量名 `WECHAT_APP_ID` / `WECHAT_APP_SECRET`；`config show` 继续脱敏，`.env` 不提交。
- **模板只负责表达**：渲染是纯确定性占位符替换（issue/articles/正文分段），不新增或改写 EditionSpec 之外的事实；模板路径相对项目根解析。
- **API 与安全预览共用样式转换**：推送前只清洗 style 属性，去除渐变/阴影等不兼容样式，保留正文与证据链接；嵌套 rgba 括号必须完整消费，避免残留非法 CSS。
- **图片走微信图床**：封面经 `material/add_material` 上传封面素材得到 `thumb_media_id`；正文远程图经 `media/uploadimg` 转微信图床 URL。单张图片上传失败不中断整篇，保留原 URL 由人工复核。
- **幂等发布记录**：迁移 `0020` 新增 `publication_records`，以 `(edition_id, channel_id)` 唯一；本地重试更新状态/`attempt_count`/`last_error`。2026-10-03 修复：内容指纹包括 HTML、作者/摘要/评论、封面候选与正文图片上传选项；账号以 AppID 的 SHA-256 指纹绑定。同内容/账号复推复用已记录的草稿，不再上传素材或新增。变化时拒绝覆盖旧草稿，需先核对删除或生成新 Edition。
- **接入流水线但不制造失败**：`run` 在 `cards` 后新增 `wechat` 末节点，`config/wechat.yaml` 的 `auto_push: true` 时自动推送；未配置密钥或 `auto_push: false` 时记为 SKIPPED 并记录原因（Job 不因此失败）。
- **保留人工搬运 SOP**：无 AppSecret / 未认证账号场景，按 `docs/operations/runbook.md` 的「人工搬运」流程（预览 HTML → 粘贴正文 → 图片转存 → 封面裁切 → 草稿复核）操作。

- **持久化意图与不确定结果**：在 `draft/add` 前提交 `push_uncertain`，成功返回后提交 `pushed`（会提交调用方会话内的待写入 Edition/运行数据）；连接中断或远端成功而本地提交失败时禁止盲重试，须在公众平台核对。明确返回业务拒绝则记录 `failed`。删除成功后同步 `deleted` 并在 payload 保留原 media_id。无新迁移，status 仍为字符串。
- **预演隔离**：`run --dry-run` 产物写入独立 `outputs/dry-run/<run-id>/`、回滚数据库且跳过整个微信阶段；信源 HTTP 与 LLM 仍会执行。

- **微信结构兼容（2026-10-04 修订）**：v2 Demo 保留作视觉基准，默认 v4。手机图证实表格列宽保留仍导致主题偏中，回读又删除 calc 宽度；当前以相邻 inline-block 保证序号/主题 10px 间距，整行背景 PNG 细线 + 128px/46px 中心遮罩完成过渡/双星，无表格/calc/负边距。article divider 注释标记只在前 N-1 条显示，旧模板不带标记时行为不变。斜纹/渐隐/信封 PNG 上传微信图床，斜纹补 min/max-height。Demo body 背景移入正文外层，6px 米色侧边 + 16px 白底内边距维持 22px 阅读起点；标题/来源左对齐，来源 span 在 a 被移除后保留蓝色。素材解析支持 src/style url()，仅模板目录内 PNG/JPEG，hash 参与指纹，替换不修改正文文字；装饰失败停止建稿，新闻图片维持原降级策略。测试前缀仅影响外部标题，typography 配置字号。最新回读/复推已通过，API 仅检验结构/样式，最终手机视觉仍需复核。

- **分享卡片内容（2026-10-04）**：2026-10-04 分享卡片改为从 Edition 已选标题确定性提取：保留 issue_title 品牌，外部标题优先前两条新闻，简介覆盖前三条；默认省略外部日期/刊号，正文品牌头部的日期/刊号保留。certainty_label 保留在后台与 Edition，2026-10-28 起不再自动拼入外部标题/简介，长文本优先按完整首句/要点缩短，必要时省略号截断。配置在 wechat.card（include_date、title_max_chars/title_max_items、digest_max_chars/digest_max_items、item_max_chars、confirmed_labels），defaults.digest 仅为空内容回退。标题/简介参与既有内容指纹、结果与发布审计；已推 Edition 不原地覆盖，使用新 Edition 供对照。

- **封面错误归因（2026-10-08）**：封面素材上传的 WechatApiError 直接传播，保留微信错误码与失败审计，禁止把 IP 白名单/凭据/权限错误静默替换为图片缺失；不会继续对所有候选图重复同类失败。图片下载失败仍可尝试下一个候选。

## 后果

- 优点：草稿可一键生成并推送，标题/作者/摘要/封面/正文图片来自模板与 Edition，减少人工搬运错误；发布动作可审计、可重试。
- 代价：引入微信 API 依赖与三个新接口（token/上传/草稿）；`auto_push` 需要真实密钥与 IP 白名单才能生效；正文远程图依赖信源图片可下载。
- 风险：图片上传或模板渲染失败可能留下带原 URL 的草稿；微信对未认证/个人账号回收 API 权限（`48001`/`40001`/`40164` 等错误需按文档排查）。
- 兼容性：原 CLI、YAML、SQLite 业务表与 `outputs/<date>/<club>/` 继续有效；`publication_records` 只追加发布审计，不影响 Edition/Fact 链路。

## 未关闭的既有边界

- 人工正式发布代码已按 ADR-0020 落地，但手机草稿复核仍待完成；发布轮询状态/恢复已修复并离线验证；定时群发、素材授权与撤回流程仍需 Phase 17 决策门。
- 单账号单 IP 白名单；多公众号/多账号仍规划。
- `report` 与 `cards` 的兼容期重复渲染、required Source/DEGRADED 传播等 Phase 10 主业务缺口不受本 ADR 影响。

## 2026-10-30 内容一致性契约

本次实际采集输入、媒体限定评分、保守聚类、Profile全栏目校验、逐条选择审计及续跑/草稿版本绑定见[ADR-0021](0021-content-selection-consistency.md)。Schema未迁移；旧Edition和已上传草稿保留。
