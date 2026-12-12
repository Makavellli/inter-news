# 蓝黑往事 M0–M5 验收记录

2026-12-13 北京时间。基线 main 9905ad4。试跑目录位于本机 outputs/verification/2026-12-13/history/stories，不入 Git。三个任务均为 REVIEW_REQUIRED，未占正式编号、未上传、未发布。历史文章是机器审校后的候审稿，需人工查证和编辑。样稿只作结构、视觉和入口参考。

## 真实试跑

| 题目与任务 ID | 版本 | 章节 | 引用文章 | 事实档案 | 语义检查 |
| --- | --- | ---: | ---: | --- | ---: |
| BS-000001 米利托 1b839b5f61934150ae9aa7937df90287 | 5 | 3 | 5 | 16 支持，2 争议 | 11 |
| BS-000002 创立 04f8824b29ae46fcb6ca96774595a250 | 5 | 6 | 5 | 14 支持，4 争议 | 18 |
| BS-000011 首冠 e21a81b0064d4569b335061104befe49 | 4 | 6 | 2 | 5 支持，3 争议，1 交叉核验 | 13 |

以表中选题 ID / 任务 ID / 版本定位 preview.html、article.html、article.json、sources.json、facts.json、quality-report.json 和 run-summary.json。最新一次仅修正长统计标签在小屏溢出，原语义审校分别为 4、4、3，保留 reviewedRevision。每个任务原始调用见前序版本 calls。配置请求 deepseek-chat，返回模型名 deepseek-flash。整个试跑目录包括发现、修订和失败重试共 97 条模型调用记录，响应 usage 合计 650863 tokens，不含独立连接检查。未核对账单。入口来自提供的样稿、人工补充的官网公开新闻及足协限定档案，不经过真实搜索网关。

开发中执行了人工定向修订和续跑。跨语言同源不升级 VERIFIED。官网 Free 标识和 Windows 原文换行曾导致抓取或校验失败。已按原字节复核，冲突证据按组保留。米利托稿纠正萨内蒂姓名、删除无依据的断球描述并并列进球分钟；创立稿修正报刊引述时间含义，区分十五人出席、四十四个签署与官网其他口径。首冠初版混入创立问题，修正研究计划后，审校又拦截无关国家队赛事的比分方向，删去两条非核心材料后重作。旧稿、未通过报告均保留。上述是分阶段实跑，未证明任意新选题可一次自动成稿。

## 验收用例

| 用例 | 结果和依据 |
| --- | --- |
| TC01 | 实跑手工创建创立专题，取 6 篇正文，成稿实际引用 5 篇。 |
| TC02 | 官网意英 3 页提取 9 个候选，合并 1 个、新增 8 个；第二次新增 0。 |
| TC03 | 未配置真实搜索网关，明确阻塞，人工 URL 正常。替身覆盖查询和失败。真实搜索未验收。 |
| TC04 | 离线同义题去重及关联；实际创立合并，穆贾尼队徽独立。 |
| TC05 | 见创立稿第 2 章和 F1–F4。不同回顾同属俱乐部，不作独立互证。 |
| TC06 | 首冠稿同时列足协与俱乐部的实际URL，交代同分、改期争议、少年队与 10 比 3。 |
| TC07–08 | 离线无正文、失败来源、未知证据和坏 JSON 被阻断。在线也出现过 NEEDS_RESEARCH。 |
| TC09–10 | 离线第 2 章中断后只补失败章节；事实和章节修订重审，旧版保留。 |
| TC11–13 | 真实三章、六章 HTML，离线无图、未授权、授权、脚本字符及 URL 检查。Chrome 无头实测 320、375、390px 均无水平滚动，斜纹加载；拦截复制命令并验证选区排除按钮，未测试真实系统粘贴。 |
| TC14–15 | 同题并发创建只成功一次；离线审批、期号复用、篡改拦截、改稿重审与模拟外部确认。未操作真实发布。 |
| TC16 | 同一 fixture 新闻 run 前后通过。未变更新闻配置、模板、调度、消息队列或投递入口。 |
| TC17 | 离线查询最多三轮，坏 JSON 仅修复一次；真实稿保留最多两轮自动修订。HTTP 退避复用原组件。 |

## 复现

```powershell
uv sync --dev
npm --prefix web ci
npm --prefix web run lint
npm --prefix web test
npm --prefix web run build
uv run pytest -q tests/test_runner_cards.py::test_run_pipeline_end_to_end
uv run pytest -q tests/test_history.py
uv run pytest -q
uv run ruff check src tests
uv run ruff format --check src tests
uv run mypy
uv run pre-commit run --all-files
uv run python -X utf8 docs/stories/verify.py outputs/verification/2026-12-13/history
```

全新 worktree 第一次全量为 317 通过、2 项 Web 失败；构建后单独重跑 Web 14 项通过。增量后全量 327 通过（含 8 个栏目用例），FastAPI TestClient 有既有弃用警告。前端 lint、构建、两项测试通过。Ruff、格式、mypy 和 pre-commit 通过。当前桌面进程向 Git 注入的空 credential helper 值在 pre-commit 子进程丢失，运行本地钩子时仅在该 PowerShell 进程设置 GIT_CONFIG_COUNT=0 后通过。verify.py 只读检查三篇试跑的版本、封存摘要、原文哈希、证据偏移、结构引用和确定性重渲染，依赖本机试跑目录。

## 仍需外部验收

未配置搜索 Provider；尚未验证微信公众号编辑器粘贴、内嵌装饰兼容、手机端及真实许可图片。可见性、来源独立性、引语及授权须编辑复核。当前只允许配置内官网公开新闻和一个足协档案。未启用定时发现、热点触发或自动配图。
