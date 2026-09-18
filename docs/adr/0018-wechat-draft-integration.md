# ADR-0018：微信公众号草稿箱对接（Phase 17 受控切片）

- 状态：Accepted（已实现，Unreleased，2026-08-23）
- 日期：2026-08-23

## 背景

模板定稿后（`wechat/meazza_post_wechat_template_refine_v2.html`），需要把 Edition 确定性渲染为公众号图文并进入草稿箱，替代纯人工复制。微信官方草稿箱 API（`draft/add`）只对已认证的订阅号/服务号开放，且需要 AppSecret 与 IP 白名单；个人主体/未认证账号无法拿到 AppSecret，仍需保留人工搬运流程。

## 决策

- **草稿箱是当前边界，不自动群发**：只进草稿箱，正式群发/定时群发仍属 Phase 17 后续，需单独 ADR 与数据批准。
- **密钥不落 YAML**：`config/wechat.yaml` 只引用环境变量名 `WECHAT_APP_ID` / `WECHAT_APP_SECRET`；`config show` 继续脱敏，`.env` 不提交。
- **模板只负责表达**：渲染是纯确定性占位符替换（issue/articles/正文分段），不新增或改写 EditionSpec 之外的事实；模板路径相对项目根解析。
- **图片走微信图床**：封面经 `material/add_material` 传临时素材得到 `thumb_media_id`；正文远程图经 `media/uploadimg` 转微信图床 URL。单张图片上传失败不中断整篇，保留原 URL 由人工复核。
- **幂等发布记录**：迁移 `0020` 新增 `publication_records`，以 `(edition_id, channel_id)` 唯一；重试只更新状态/`attempt_count`/`last_error`，不重复创建草稿。
- **接入流水线但不制造失败**：`run` 在 `cards` 后新增 `wechat` 末节点，`config/wechat.yaml` 的 `auto_push: true` 时自动推送；未配置密钥或 `auto_push: false` 时静默跳过。
- **保留人工搬运 SOP**：无 AppSecret / 未认证账号场景，按 `docs/operations/runbook.md` 的「人工搬运」流程（预览 HTML → 粘贴正文 → 图片转存 → 封面裁切 → 草稿复核）操作。

## 后果

- 优点：草稿可一键生成并推送，标题/作者/摘要/封面/正文图片来自模板与 Edition，减少人工搬运错误；发布动作可审计、可重试。
- 代价：引入微信 API 依赖与三个新接口（token/上传/草稿）；`auto_push` 需要真实密钥与 IP 白名单才能生效；正文远程图依赖信源图片可下载。
- 风险：图片上传或模板渲染失败可能留下带原 URL 的草稿；微信对未认证/个人账号回收 API 权限（`48001`/`40001`/`40164` 等错误需按文档排查）。
- 兼容性：原 CLI、YAML、SQLite 业务表与 `outputs/<date>/<club>/` 继续有效；`publication_records` 只追加发布审计，不影响 Edition/Fact 链路。

## 未关闭的既有边界

- 正式群发/定时群发、素材授权与撤回流程仍需 Phase 17 决策门。
- 单账号单 IP 白名单；多公众号/多账号仍规划。
- `report` 与 `cards` 的兼容期重复渲染、required Source/DEGRADED 传播等 Phase 10 主业务缺口不受本 ADR 影响。
