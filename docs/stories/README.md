# 蓝黑往事 · 维护与使用

从项目根运行，先看[集成调查](current-system-integration.md)、[验收记录](acceptance.md)和[ADR-0028](../adr/0028-nerazzurri-stories.md)。仅本机 CLI，无需重启新闻服务。命令不会调用微信。正式发文仍由人操作。

## 准备与选题

```powershell
uv sync --dev
uv run python -m club_news.history --help
uv run python -m club_news.history discover
uv run python -m club_news.history seeds
uv run python -m club_news.history add '1908年的那个夜晚：国际米兰为何而生？' CLUB_HISTORY --url https://www.inter.it/it/notizie/inter-115
uv run python -m club_news.history list --category CLUB_HISTORY
uv run python -m club_news.history show BS-000002
```

使用 config/ai.yaml 的 openai_compat 和其 api_key_env（本项目 DEEPSEEK_API_KEY），通过本地 .env 或进程环境提供。联网操作会向该模型提交研究片段和编辑材料并产生用量。config/history.yaml 管理 P01–P07b、权重、分类、试题、入口、站点路径、来源组、限额与母版。改提示时递增 version；重试会保留成功节点，主动改稿用新版本。CLUB_NEWS_CONFIG_DIR 和 CLUB_NEWS_OUTPUT_DIR 生效。独立试跑可先设置后者为 outputs/history-test。

discover 默认只读明确配置的公开详情。discover --query Milito 需要自备 HTTPS 搜索网关，searchEndpoint 为 GET 地址，query 参数 q、count，可选 Bearer 密钥 HISTORY_SEARCH_KEY。返回 {"results":[{"url":"https://..."}]}。英文与意大利文检索词按种子生成。只获取允许目录中的页面，摘要不作事实。未配置时搜索发现报 SEARCH_UNAVAILABLE，专题仍可用选题自带和手工 URL。新增站点须先记录来源审查、许可和 robots，不能只改配置。参见 [FIGC 限定页面](figc-dossier.md)。

seeds 对五题逐一调用模型评分去重，可能合并已有题，不占用样稿期号。list 支持 --query、--minimum、--status。编号以实际返回为准。80 分优先推荐，65 起储备，低分或关系不确定为 CANDIDATE。指定编辑可调整标题、角度、日期精度、关键词等，或通过 status 设置 READY、DISABLED、CANDIDATE。合并用 {"mergeInto":"BS-000001"}，旧记录保留。不要把未经确认的样稿当成已发布记录。

## 选定与生产

```powershell
$topic = 'BS-000002'  # 换成上一步实际编号
'{"status":"READY"}' | Set-Content -Encoding utf8 topic.json
uv run python -m club_news.history edit $topic editor topic.json
$task = uv run python -m club_news.history start $topic --url https://www.inter.it/en/news/2021-03-27-history-inter-crest --brief '围绕创立与队徽写作' | ConvertFrom-Json
uv run python -m club_news.history run $task
uv run python -m club_news.history tasks
uv run python -m club_news.history show $task
```

--url 可重复。选题只允许一个活跃任务。生产命令同步执行。默认一次最多 15 个来源，抓取串行，至多两轮补查、两轮文案修订，每次模型请求最多三次技术尝试、其中结构修复最多一次。少于五份有效资料时注意复查来源覆盖。同组转载不能交叉验证。核验标签反映来源类型与分组，语义支持、引语、争议和图片内容仍需编辑核实。写作只允许间接转述，不使用未核实的人物直接引语。

outputs/stories 下 catalog.json 索引选题、任务、期号及操作记录，discovery 保存发现资料与模型调用，sources 为私有原文快照。每个 选题ID/任务ID/版本号 下检查 run-summary.json、research-plan.json、sources.json、facts.json、outline.json、chapters、editing、repair、assets.json、article.json、quality-report.json、metadata.json、article.html 与 preview.html。原始模型记录见各版 calls，含时间、版本、返回模型与用量。evidence 的 start/end 为解码后原文字符偏移，contentHash 为原文 JSON 字符串的 UTF-8 SHA-256。勿把原文和调用记录提交或公开。

## 恢复与修改

FAILED 或异常中断先查看 run-summary.json 的节点和错误，再执行相同 run 命令。成功且输入相同的节点按哈希复用。NEEDS_RESEARCH 查 missing，补充 URL 或修正事实后再运行。REWRITE_REQUIRED 表示自动修订已达上限。不要直接改生成文件。所有审核命令需带当前版本号和操作者。以下以版本 1 为例。

```powershell
'{"rewrite":"CH02"}' | Set-Content -Encoding utf8 change.json
uv run python -m club_news.history review $task 1 editor revise --patch change.json
uv run python -m club_news.history run $task
```

每次 patch 选一种操作。新版本保留人工改稿。依赖摘要变化时后续章节会重算。

* {"urls":["https://www.inter.it/en/news/inter-115"]} 补充材料并重新研究。
* {"facts":{"facts":[...],"missing":[]}} 提交完整修订档案。每条只取 factId、questionIds、statement、core、refs、date、conflict、note，可选 rejected。refs 用该版原文的 S…:E… 键；程序重算证据、覆盖与状态。
* {"outline":{...}} 用 outline.json 完整结构。{"CH02":{...}} 用该章 chapters/CH02.json 完整结构。章节 ID、引用范围与核心覆盖重新检查。
* {"assets":[{"target":"CH02","url":"https://example.org/photo.jpg","source":"https://example.org/credit","creator":"作者","license":"许可依据","licenseStatus":"UNKNOWN","confirmed":false,"caption":"图注","illustration":false}]} 替换整组素材；target 也可为 COVER。只有 APPROVED 且 confirmed 为 true 并有署名、许可和来源的图片才渲染。示意图须标 illustration，预览会加载外链。
* 仅模板排版调整用 review $task 2 editor rerender。只有已封存稿件可用。保留原语义审校版本并重新等待人工批准。

## 整稿精编与图文校样

栏目自制插画可在素材中设置 `internalCredit: true`，仅当 illustration 为 true、使用本地 media 且没有外部 source 时，正文省去作者及生成方式一行。图题和插画分类保留，作者及生成方式仍需记入 assets.json。旧稿省略该字段时保持原样。外部史料图始终保留来源。

已核对图文对应关系但仅供本地看样的图片，使用本地 media、confirmed 为 true 和 licenseStatus 为 PROOF_ONLY。仅 --proof-only 无期号校样展示，普通运行会过滤。确认可用后在新修订中替换整组 assets 并更新相应许可信息，再进行常规审校。不要把离线预览当作已批准稿。

每版的 image-plan.json 列出封面、章节主题和已关联的图注。先选一张能传达主题的封面，再给有具体人物、事件或物件的段落配图。未提供合适且可用的素材时仍可写作，系统不搜索或擅自授权图片。正文首次使用某一来源时在该章内加引用编号，编号和链接由证据生成。历史争议影响理解时交代相关当事方；进球分钟一类次要差异可采用各方都支持的时间范围。核稿意见只进入审核记录。常见旁白由 history.yaml 中的 editorialChecks 拦截。

可用 {"article":{...},"outline":{...},"assets":[...]} 作为一次 revise 的 patch。article 只含 title、subtitle、summary、historicalYear、historicalDate、archiveTag、prologue、epilogue、interactionQuestion、chapters、timeline、statistics。不要传入旧的编号、来源、审校结果或 HTML。outline 和 assets 可省略以沿用当前版本。合并或拆分章节时同步更新大纲及 factIds。实际示例见本地验收目录 editorial 下的三个 *-patch.json。

素材支持 detail 图说、maxWidth 像素宽度和 afterParagraph。0 放在章标题后、1 放在第一段后，省略则放章末。封面 target 为 COVER。档案图给出原始页面、作者与许可，illustration 为 true 时单独标识为插画。本地自制插画可省略外部来源，注明创作者与生成方式。将 PNG/JPEG 放入 stories/media，使用文件实际 SHA-256 小写十六进制加 .png 或 .jpg 作为文件名，填入 media 并省略 url；单图上限 8,000,000 字节。未批准或未确认素材仍会被过滤。

```powershell
uv run python -m club_news.history review $task 2 editor revise --patch manuscript.json
uv run python -m club_news.history run $task --proof-only
```

本地校样不联网调用模型，状态 PROOF_READY。用 preview.html 切换手机宽度和展开阅读。article.html 是纯文章片段。校样不能批准。确认允许将新稿及相关原文证据发送到配置的模型服务后，普通 run 命令可对该版做独立语义复审，编辑提交的全文不会被自动重写。审校拦截时保留意见，按新版本修改。

## 审核与归档

核对质量报告、事实出处、图片授权、标题摘要和手机预览。preview.html 有复制按钮，article.html 只含正文。微信可能过滤内嵌斜纹或外链，需在实际后台预览和替换允许素材。正式批准前核对历史已用期号；如已有期号，在首次批准前将 config/history.yaml 的 lastIssued 设为已确认使用的最大期号。

```powershell
uv run python -m club_news.history review $task 2 editor approve
```

批准在 approved/ 生成带正式期号版本。修改后必须重审，同任务复用期号。取消使用 cancel。实际发布后才可用 review $task 2 editor publish-confirm --patch published.json 登记，JSON 含 link（真实 HTTPS 链接）与 publishedAt（带时区的实际 ISO 时间）。没有微信上传、定时生产或自动发布。操作者名称是本地审计说明，不提供账户认证。备份时停止栏目操作，完整复制 stories 目录。

默认独立编号从 001 开始。样稿 VOL002 未按发布记录导入。若实际已用过编号，先确认历史再设置初始编号，不要在不同输出根分别签发正式期号。
