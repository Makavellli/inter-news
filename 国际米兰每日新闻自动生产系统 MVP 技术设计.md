# 国际米兰每日新闻自动生产系统 MVP 技术设计

> 历史基线说明（2026-08-11）：本文是项目启动时的原始概念设计，包含已被实现、修订或推迟的建议，不再作为当前代码、表结构或阶段状态的权威规格。当前状态见 `README.md`，实施阶段见 `ROADMAP.md`，当前架构见 `docs/architecture.md`，Phase 11+ 模块化/情境化/多渠道设计见 `docs/design/modular-editorial-platform.md`。

## 1. 项目目标

开发一套每天自动执行的国际米兰新闻生产流水线：

```text
新闻采集
  ↓
正文提取
  ↓
标准化
  ↓
去重
  ↓
事件聚类
  ↓
原始来源追踪
  ↓
事实抽取
  ↓
可信度判断
  ↓
新闻价值排序
  ↓
中文日报生成
  ↓
新闻卡片 / 封面生成
  ↓
Markdown / HTML / JSON 输出
```

第一阶段只支持：

> 国际米兰

但系统不得将：

- 俱乐部
- 新闻来源
- 关键词
- 记者
- 新闻分类
- 可信度
- 输出语言

硬编码到业务代码中。

未来增加 AC 米兰、尤文、曼联、皇马时，应主要通过增加配置实现。

---

# 2. 第一阶段非目标

MVP 暂时不开发：

- Web 管理后台
- 用户系统
- MySQL
- Redis
- Kafka
- Elasticsearch
- 分布式任务
- Kubernetes
- 复杂工作流平台
- 自动微信公众号发布
- 自动微博发布
- App
- 多租户

第一阶段目标只有一个：

> **每天稳定生成一份质量足够高、事实有出处、重复率低的国际米兰中文日报。**

---

# 3. 推荐技术栈

## 3.1 主技术栈

推荐：

```text
Python 3.12+
```

主要组件：

```text
HTTP
httpx

HTML解析
BeautifulSoup / selectolax

RSS
feedparser

数据库
SQLite

ORM
SQLAlchemy

配置
YAML

数据模型
Pydantic

CLI
Typer

日志
structlog / Python logging

HTML转图片
Playwright

文本相似度
RapidFuzz

AI调用
Provider SPI

测试
pytest
```

第一阶段尽量不要引入：

```text
Celery
Redis
Kafka
Airflow
LangChain
复杂 Agent Framework
```

否则项目会快速变重。

---

# 4. 项目目录

建议最终结构：

```text
club-news-agent/
│
├── AGENTS.md
├── README.md
├── IMPLEMENTATION_PLAN.md
├── pyproject.toml
├── .env.example
├── .gitignore
│
├── config/
│   ├── app.yaml
│   ├── clubs.yaml
│   ├── sources.yaml
│   ├── reporters.yaml
│   ├── scoring.yaml
│   └── prompts.yaml
│
├── prompts/
│   ├── extract_facts.md
│   ├── classify_news.md
│   ├── cluster_review.md
│   ├── story_summary.md
│   ├── daily_report.md
│   ├── short_report.md
│   └── image_prompt.md
│
├── src/
│   └── club_news/
│       │
│       ├── __init__.py
│       ├── cli.py
│       ├── config.py
│       │
│       ├── domain/
│       │   ├── source.py
│       │   ├── news.py
│       │   ├── story.py
│       │   ├── fact.py
│       │   └── report.py
│       │
│       ├── sources/
│       │   ├── base.py
│       │   ├── registry.py
│       │   ├── rss.py
│       │   ├── webpage.py
│       │   ├── official_inter.py
│       │   ├── social.py
│       │   └── web_search.py
│       │
│       ├── extraction/
│       │   ├── article.py
│       │   ├── metadata.py
│       │   └── origin_source.py
│       │
│       ├── pipeline/
│       │   ├── collector.py
│       │   ├── normalizer.py
│       │   ├── deduplicator.py
│       │   ├── classifier.py
│       │   ├── clusterer.py
│       │   ├── fact_extractor.py
│       │   ├── verifier.py
│       │   ├── scorer.py
│       │   └── reporter.py
│       │
│       ├── ai/
│       │   ├── base.py
│       │   ├── codex_provider.py
│       │   └── mock_provider.py
│       │
│       ├── render/
│       │   ├── markdown.py
│       │   ├── html.py
│       │   ├── card.py
│       │   └── templates/
│       │
│       ├── storage/
│       │   ├── db.py
│       │   ├── models.py
│       │   └── repository.py
│       │
│       └── jobs/
│           └── daily.py
│
├── tests/
│   ├── sources/
│   ├── pipeline/
│   ├── fixtures/
│   └── integration/
│
├── data/
│   ├── club_news.db
│   └── cache/
│
└── outputs/
```

---

# 5. 最核心的领域对象

整个项目建议只围绕以下几个核心对象设计：

```text
Source
NewsItem
Story
Fact
StorySource
DailyReport
```

关系：

```text
Source
  │
  │采集
  ▼
NewsItem
  │
  │聚合
  ▼
Story
  │
  │抽取
  ▼
Fact
  │
  ▼
DailyReport
```

---

# 6. Source 模型

Source 表示新闻采集源。

例如：

```json
{
  "id": "fcinternews",
  "club_id": "inter",
  "type": "rss",
  "name": "FCInterNews",
  "priority": 85,
  "enabled": true
}
```

建议字段：

```text
id
club_id

name
type

homepage
feed_url

language

priority

role

enabled

fetch_interval
timeout

config
```

其中：

```text
type
```

允许：

```text
rss
webpage
api
social
youtube
web_search
```

而：

```text
role
```

允许多个：

```text
authority
primary
reporting
discovery
discovery_only
transfer_authority
media
secondary
```

---

# 7. NewsItem 数据模型

`NewsItem` 是整个系统最重要的数据结构之一。

任何来源抓下来之后，都必须转换成统一的 NewsItem。

建议：

```python
class NewsItem:

    id: str

    club_id: str

    source_id: str
    source_name: str

    source_type: str

    title: str

    url: str
    canonical_url: str

    author: str | None

    published_at: datetime | None
    collected_at: datetime

    language: str

    summary: str | None
    content: str | None

    image_url: str | None

    category: str | None

    original_source: str | None
    original_source_url: str | None

    content_hash: str | None

    status: str
```

---

# 8. 为什么 canonical_url 很重要

同一篇文章可能有：

```text
https://xxx/article?id=1
https://xxx/article?id=1&utm_source=xxx
https://xxx/article?id=1?ref=twitter
```

必须统一变成：

```text
https://xxx/article?id=1
```

需要删除：

```text
utm_source
utm_medium
utm_campaign
fbclid
gclid
ref
```

否则去重会失败。

---

# 9. NewsItem Status

推荐：

```text
COLLECTED
FETCHED
NORMALIZED
DUPLICATE
CLUSTERED
FAILED
IGNORED
```

这样方便观察整个流水线。

---

# 10. 新闻去重设计

不要只做一种去重。

建议四层。

---

## 第一层：URL 精确去重

```text
canonical_url ==
```

直接判断重复。

---

## 第二层：Content Hash

正文清洗后：

```text
SHA256(normalized_content)
```

完全一样：

```text
duplicate
```

---

## 第三层：标题相似度

例如：

```text
Inter close to signing Player A

Inter Milan closing in on Player A deal
```

RapidFuzz：

```text
token_set_ratio
```

例如：

```text
score >= 90
```

作为疑似重复。

但这里只判断：

> 同一篇文章被不同入口收录

不能直接认为它们是同一新闻源。

---

## 第四层：语义事件相似度

这是 Story Cluster 处理。

例如：

```text
Romano:
Inter agree personal terms with Player A

Sky:
Inter continue negotiations for Player A

Di Marzio:
Player A deal progressing
```

它们不是重复文章。

但属于：

> 同一个 Story。

---

# 11. 去重与聚类一定要分开

这是项目中非常容易写错的一点：

```text
Duplicate
≠
Same Story
```

Duplicate：

```text
同一篇内容
```

Story：

```text
不同文章描述同一件事
```

正确关系：

```text
30篇文章
 ↓
去重
 ↓
24篇不同文章
 ↓
事件聚类
 ↓
7个Story
```

最终 AI 面对的是：

```text
7个Story
```

而不是：

```text
30篇新闻
```

---

# 12. Story 数据模型

建议：

```python
class Story:

    id: str

    club_id: str

    title: str

    category: str

    entities: list[str]

    first_seen_at: datetime
    last_seen_at: datetime

    status: str

    official_status: str

    confidence_score: float
    importance_score: float

    source_count: int
    independent_source_count: int

    summary: str | None
```

---

# 13. Story Categories

国际米兰 MVP：

```text
OFFICIAL
TRANSFER
TEAM
TRAINING
INJURY
MATCH
INTERVIEW
YOUTH
MANAGEMENT
FINANCE
SOCIAL
OTHER
```

注意：

```text
TRANSFER
```

是新闻主题。

而：

```text
OFFICIAL
```

可以同时是来源状态。

因此最好再定义：

```text
confirmation_status
```

---

# 14. Confirmation Status

推荐：

```text
OFFICIAL
CONFIRMED
HIGHLY_REPORTED
REPORTED
RUMOR
UNVERIFIED
```

定义：

### OFFICIAL

来源：

```text
Inter
Serie A
UEFA
FIFA
俱乐部对手官网
球员本人正式声明
```

---

### CONFIRMED

没有国米官方声明，但有可靠直接证据。

---

### HIGHLY_REPORTED

两个及以上：

```text
独立高可信原始来源
```

例如：

```text
Romano
+
Di Marzio
```

---

### REPORTED

一个较可靠来源报道。

---

### RUMOR

可信度有限。

---

### UNVERIFIED

只有聚合站、论坛、未知网站等。

默认：

```text
不进入日报
```

---

# 15. StorySource

Story 和新闻来源之间不能简单 Many-to-Many。

需要保存具体传播关系。

建议：

```python
class StorySource:

    story_id: str
    news_item_id: str

    publisher: str

    original_source: str | None

    original_reporter: str | None

    is_original: bool

    source_reliability: float

    claim_type: str
```

例如：

```text
Romano 推文
```

：

```text
publisher = Fabrizio Romano
original_source = Fabrizio Romano
is_original = true
```

FCInter1908 转述：

```text
publisher = FCInter1908
original_source = Fabrizio Romano
is_original = false
```

---

# 16. 独立信源识别

假设抓到：

```text
FCInter1908 → Romano
SempreInter → Romano
NewsNow → FCInter1908 → Romano
Twitter转发 → Romano
```

数据库中：

```text
articles = 4

independent_sources = 1
```

而不是：

```text
4
```

这是可信度判断的基础。

---

# 17. Origin Source 提取

第一阶段采用：

```text
规则
+
AI辅助
```

规则优先。

常见模式：

```text
Romano:
According to Fabrizio Romano
reports Sky Italia
according to Gazzetta
as reported by Di Marzio
Moretto reports
ANSA reports
```

首先正则 + Reporter Dictionary。

例如：

```yaml
reporters:

  - id: fabrizio_romano

    aliases:
      - Fabrizio Romano
      - Romano
      - @FabrizioRomano

    reliability:
      transfer: 95
      general: 85
```

AI 只处理规则无法确定的情况。

---

# 18. Reporter Reliability

记者信誉不能只是：

```text
记者 = 90
```

建议按领域。

例如：

```yaml
fabrizio_romano:

  transfer: 95

  injury: 65

  tactical: 50

  management: 75
```

同理：

```text
俱乐部官网
```

关于：

```text
官方签约 = 100
```

但关于：

```text
未来转会意向
```

往往根本不会主动报道。

可信度需要结合：

```text
来源
+
领域
```

---

# 19. Fact 数据模型

Story 形成之后：

> 不直接写文章。

先抽取 Fact。

建议：

```python
class Fact:

    id: str

    story_id: str

    claim: str

    subject: str | None
    predicate: str | None
    object: str | None

    confidence: float

    status: str

    source_ids: list[str]

    independent_source_count: int

    is_official: bool

    contradiction: bool
```

例如：

```json
{
  "claim": "国际米兰正在与Player A所在俱乐部谈判",
  "confidence": 0.89,
  "sources": [
    "romano",
    "dimarzio"
  ],
  "independent_source_count": 2
}
```

---

# 20. 为什么 Fact Ledger 非常重要

假设有：

```text
Romano：
转会费约3000万

Gazzetta：
转会费约3500万

某网站：
转会费4000万
```

系统不能生成：

> 转会费为4000万。

Fact Ledger 应该变成：

```text
事实：

双方正在谈判
高可信

金额：

3000~3500万欧元
存在不同报道

4000万
低可信
```

最终文章：

> 多家意大利媒体确认双方正在进行谈判。关于转会金额目前存在不同说法，较可靠报道集中在约3000万至3500万欧元区间。

而不是 AI 自己挑一个数字。

---

# 21. Fact Status

建议：

```text
VERIFIED
SUPPORTED
DISPUTED
SINGLE_SOURCE
LOW_CONFIDENCE
REJECTED
```

最终写稿允许：

```text
VERIFIED
SUPPORTED
SINGLE_SOURCE
```

但 SINGLE_SOURCE 必须明确写：

```text
“据 XXX 报道”
```

---

# 22. 事实冲突检测

例如：

```text
Source A：
Player A 周一体检

Source B：
Player A 周二体检
```

不能生成：

```text
Player A 将在周一体检
```

应记录：

```text
contradiction = true
```

最终：

> 关于具体体检时间，目前不同消息源存在差异。

---

# 23. 事件聚类策略

第一版建议：

```text
规则粗聚类
+
AI复核
```

不要每两篇新闻都调用 AI。

---

## 阶段 A：候选聚类

提取：

```text
people
clubs
competition
date
keywords
category
```

例如：

```text
Player A
Inter
Transfer
```

产生候选 Key：

```text
TRANSFER:INTER:PLAYER_A
```

---

## 阶段 B：标题相似度

例如：

```text
>= 70
```

进入同一候选 Story。

---

## 阶段 C：时间窗口

转会新闻：

```text
72小时
```

比赛新闻：

```text
24~48小时
```

伤病：

```text
7天
```

---

## 阶段 D：AI 判断

AI 只回答：

```text
这几篇文章是否描述同一个现实世界事件？

YES
NO
UNCERTAIN
```

不要让 AI 在这个阶段写摘要。

---

# 24. Story 生命周期

建议：

```text
NEW
ACTIVE
UPDATED
OFFICIAL
STALE
CLOSED
```

例如：

```text
Day 1
Romano报道
NEW

Day 2
Di Marzio跟进
UPDATED

Day 3
Inter官网宣布
OFFICIAL

Day 4+
CLOSED
```

这样可以解决：

> 同一转会连续报道 10 天，每天日报都像第一次发生。

---

# 25. Daily Delta

日报应该重点写：

```text
本业务日发生了什么变化
```

而不是：

```text
这个 Story 的所有历史。
```

Story 需要保存：

```text
previous_summary
current_summary
```

AI 生成：

```text
delta
```

例如：

昨日：

> 国米已与球员团队接触。

今日：

> Romano 表示俱乐部层面谈判已经启动。

日报应该写：

> 该转会在本业务日出现新进展：谈判已经从球员层面推进到俱乐部之间。

这是未来日报质量的关键。

---

# 26. Importance Score

我建议评分满分：

```text
100
```

公式：

```text
Importance =

30% Event Importance
+
25% Source Reliability
+
20% Freshness
+
15% Independent Confirmation
+
10% Inter Relevance
```

---

# 27. Event Importance

配置：

```yaml
event_importance:

  official_transfer: 100

  major_injury: 95

  match_result: 92

  coach_change: 95

  major_transfer_report: 90

  lineup_news: 82

  press_conference: 72

  training_update: 65

  minor_transfer_rumor: 55

  social_post: 30
```

---

# 28. Freshness

例如：

```text
0~6小时       100

6~12小时       90

12~24小时      80

24~36小时      60

36~72小时      30
```

不过：

```text
官方确认
```

不应该因为 25 小时前发布就降到很低。

因此 Freshness 只是其中一部分。

---

# 29. Independent Confirmation

例如：

```text
0 independent reliable
0

1
55

2
80

3+
100

official
100
```

---

# 30. Story Confidence

Importance 和 Confidence 必须分开。

例如：

> “梅西加盟国际米兰”

可能：

```text
Importance = 100
Confidence = 10
```

绝不能因为“很重要”就进入头条正文。

推荐：

```text
confidence >= 80
可以进入核心正文

65~79
可以进入“据报道”

50~64
只能进入转会简讯

<50
默认不发布
```

---

# 31. 推荐 Confidence 公式

```text
Confidence =

45% Best Original Source
+
30% Independent Confirmation
+
15% Evidence Quality
+
10% Source Agreement
```

如果：

```text
Official
```

直接：

```text
100
```

---

# 32. 新闻生产门槛

最终日报进入规则：

```text
IF confidence >= 80
AND importance >= 70

→ HEADLINE / MAIN
```

```text
confidence >= 65
AND importance >= 55

→ NEWS
```

```text
confidence >= 50
AND importance >= 45

→ BRIEF
```

其他：

```text
IGNORE
```

---

# 33. AI Provider 抽象

这一层很重要。

不要业务代码直接：

```python
subprocess.run(["codex", ...])
```

应该：

```python
class AIProvider(Protocol):

    def extract_facts(...)

    def classify_story(...)

    def summarize_story(...)

    def write_daily_report(...)
```

实现：

```text
CodexProvider

OpenAIProvider

MockProvider
```

第一阶段：

```text
CodexProvider
```

未来：

```text
OpenAI Responses API
```

只换 Provider。

---

# 34. CodexProvider

Codex 不应该负责抓网页。

Codex 主要负责：

```text
分类
事件判断
Fact Extraction
语言总结
新闻写作
```

程序：

```text
Python
```

负责：

```text
HTTP
HTML
RSS
DB
去重
存储
调度
图片模板
```

推荐边界：

```text
确定性工作 → Python

语言/语义工作 → Codex/LLM
```

---

# 35. AI 输入必须结构化

不要：

```text
这里有20篇文章，请帮我总结。
```

应该：

```json
{
  "story_id": "...",
  "category": "TRANSFER",

  "sources": [
    {
      "publisher": "FCInter1908",
      "original_source": "Romano",
      "reliability": 95,
      "title": "...",
      "content": "..."
    }
  ]
}
```

Prompt：

```text
仅根据提供材料提取事实。

不得使用模型记忆补充新闻。

不得推测缺失的：
- 金额
- 日期
- 合同年限
- 伤病类型
- 球员态度

如果不同来源冲突，必须输出 contradiction。
```

---

# 36. Codex 输出必须 JSON

例如：

```json
{
  "facts": [
    {
      "claim": "...",
      "sources": ["..."],
      "confidence": 0.91,
      "status": "SUPPORTED"
    }
  ],
  "contradictions": []
}
```

不要在 Pipeline 中依赖自然语言结果。

---

# 37. Daily Report 数据模型

建议先生成结构化 DailyReport：

```json
{
  "club": "inter",

  "date": "2026-08-10",

  "headline": [],

  "official": [],

  "transfer": [],

  "team": [],

  "injury": [],

  "match": [],

  "interview": [],

  "briefs": []
}
```

然后：

```text
DailyReport
 ↓
Markdown Renderer
 ↓
HTML Renderer
 ↓
Social Renderer
```

而不是 AI 同时控制所有格式。

---

# 38. 新闻正文风格

默认写成：

```text
新闻编辑风格
```

而不是：

```text
球迷自媒体夸张风格
```

例如：

错误：

> 国米重磅出手！超级新援真的要来了！

推荐：

> 国际米兰的转会谈判出现新的进展。

---

# 39. 标题规则

标题避免：

```text
重磅
炸裂
官宣在即
彻底沸腾
终于来了
```

除非以后专门配置自媒体模式。

默认：

```text
事实优先
```

---

# 40. 来源显示方式

正文：

> 据 Fabrizio Romano 报道……

尾部：

```text
信息来源：

• Inter Official
• Fabrizio Romano
• Sky Sport Italia
```

每条 Story 保存 URL。

HTML 中：

```text
可点击原文
```

---

# 41. 每日任务流程

最终 CLI：

```bash
python -m club_news run --club inter
```

实际执行：

```text
1 Load Config

2 Acquire Run Lock

3 Collect Sources

4 Fetch Articles

5 Normalize

6 Deduplicate

7 Detect Original Sources

8 Classify

9 Cluster Stories

10 Extract Facts

11 Verify Facts

12 Calculate Confidence

13 Calculate Importance

14 Select Daily Stories

15 Generate Daily Report

16 Render Markdown

17 Render HTML

18 Render Cards

19 Save Execution Report

20 Release Lock
```

---

# 42. 为什么需要 Run Lock

防止：

```text
07:00任务还没完成

07:05又启动一次
```

SQLite 建一张：

```text
job_run
```

如果：

```text
RUNNING
```

并且还没超过：

```text
max_runtime
```

拒绝新任务。

---

# 43. JobRun

字段：

```text
id

club_id

started_at

finished_at

status

items_collected

items_failed

duplicates

stories

published_stories

error_message
```

Status：

```text
RUNNING
SUCCESS
PARTIAL_SUCCESS
FAILED
```

---

# 44. 对失败的容忍

非常重要：

```text
10个来源
```

不能：

```text
FCInter1908挂了
→
整个日报失败
```

正确：

```text
Inter 官网 OK
Romano OK
Sky OK
FCInterNews OK
FCInter1908 FAILED
...
```

最后：

```text
PARTIAL_SUCCESS
```

仍然生成日报。

execution-report：

```json
{
  "sources_total": 10,
  "sources_success": 9,
  "sources_failed": 1
}
```

---

# 45. Source 健康度

建议第一版就保存：

```text
last_success_at
last_failure_at
failure_count
consecutive_failures
last_error
```

如果：

```text
连续失败 >= 5
```

输出：

```text
SOURCE_DEGRADED
```

方便以后调整来源。

---

# 46. 网页抓取原则

优先：

```text
RSS
```

其次：

```text
网站公开 JSON/API
```

再其次：

```text
HTML
```

最后：

```text
浏览器渲染
```

因为成本大致：

```text
RSS
最低
 ↓
API
 ↓
HTML
 ↓
Playwright
最高
```

不要所有页面都 Playwright。

---

# 47. Source Adapter SPI

接口：

```python
class SourceAdapter(ABC):

    @abstractmethod
    def supports(self, source: SourceConfig) -> bool:
        ...

    @abstractmethod
    async def collect(
        self,
        source: SourceConfig,
        since: datetime
    ) -> list[NewsItem]:
        ...
```

实现：

```text
RSSSourceAdapter

GenericWebSourceAdapter

InterOfficialAdapter

YouTubeAdapter

SocialAdapter

WebSearchAdapter
```

---

# 48. 为什么 Inter 官网最好做独立 Adapter

虽然：

```text
GenericWebSource
```

可以抓。

但最高优先级官网建议：

```text
InterOfficialAdapter
```

因为可以针对：

```text
分类
日期
作者
正文
Hero Image
视频
Metadata
```

做更可靠解析。

---

# 49. WebSearch 不是普通 Source

WebSearch 应该分成：

```text
Discovery Pipeline
```

只有满足：

```text
高相关
+
现有来源没有覆盖
```

才进一步抓文章。

避免每天搜出：

```text
几百篇SEO站
```

---

# 50. WebSearch 查询策略

国际米兰：

```text
"Inter Milan" transfer

"Inter" Serie A

"FC Internazionale"

"Inter Milan" injury

"Inter Milan" mercato

"Internazionale" calciomercato
```

限定：

```text
过去24~36小时
```

---

# 51. Search Discovery 进入系统的门槛

搜索发现文章：

```text
domain reputation >= threshold
```

或者：

```text
文章引用已知记者/媒体
```

否则：

```text
DISCOVERY_ONLY
```

---

# 52. SQLite 表设计

第一阶段建议这些表：

```text
clubs

sources

reporters

news_items

stories

story_items

story_sources

facts

fact_sources

job_runs

source_runs

daily_reports
```

配置仍以 YAML 为主。

SQLite 主要保存：

```text
运行数据
```

---

# 53. news_items 表

核心字段：

```sql
id

club_id

source_id

title

url

canonical_url

author

published_at

collected_at

language

summary

content

content_hash

category

original_source

original_reporter

status

created_at

updated_at
```

索引：

```text
canonical_url UNIQUE

content_hash

published_at

club_id + published_at

source_id + published_at
```

---

# 54. stories

```text
id

club_id

canonical_title

category

confirmation_status

confidence_score

importance_score

first_seen_at

last_seen_at

summary

previous_summary

status
```

---

# 55. story_items

```text
story_id
news_item_id
```

唯一：

```text
story_id + news_item_id
```

---

# 56. facts

```text
id

story_id

claim

confidence_score

status

is_official

has_conflict

created_at
```

---

# 57. fact_sources

```text
fact_id

news_item_id

support_type
```

support_type：

```text
SUPPORT
CONTRADICT
MENTION
```

---

# 58. 输出目录

例如：

```text
outputs/
└── 2026-08-10/
    └── inter/
        │
        ├── 00-execution-report.json
        │
        ├── 01-collected.json
        │
        ├── 02-deduplicated.json
        │
        ├── 03-stories.json
        │
        ├── 04-facts.json
        │
        ├── 05-ranking.json
        │
        ├── daily-report.json
        │
        ├── daily-report.md
        │
        ├── daily-report.html
        │
        └── images/
            ├── cover.png
            ├── headline-01.png
            └── transfer-01.png
```

这些中间文件非常重要。

以后发现：

> 本业务日文章为什么写错了？

可以逐层追踪。

---

# 59. 新闻卡片

第一版：

```text
HTML
+
CSS
+
Playwright Screenshot
```

不要 AI Image。

模板：

```text
1080 × 1440
```

封面：

```text
INTER DAILY

国际米兰每日新闻

2026.08.10

今日焦点
3条
```

内容卡：

```text
TRANSFER

国际米兰转会动态

标题

简讯

来源：
Romano / Sky
```

---

# 60. 图片生成第二阶段再做

未来：

```text
ImageProvider
```

接口：

```python
class ImageProvider:

    def generate_editorial_image(
        self,
        story: Story
    ) -> Path:
        ...
```

可实现：

```text
OpenAIImageProvider
```

但第一阶段：

```text
TemplateImageProvider
```

即可。

---

# 61. 日报运行时间建议

假设最终主要面向中文用户。

可以每天：

```text
北京时间 08:00
```

抓：

```text
过去30小时
```

这样可以覆盖大部分欧洲晚间新闻。

未来如果希望更及时：

```text
08:00
18:00
```

一天两期。

但 MVP：

> 每天一次。

---

# 62. 第一阶段开发顺序

不要让 Codex 一次写完。

分成 8 个阶段。

---

## Phase 1：项目骨架

完成：

```text
Python项目
配置加载
CLI
日志
SQLite
基础数据模型
```

验收：

```bash
python -m club_news --help

python -m club_news config validate
```

---

## Phase 2：Source Framework

完成：

```text
SourceAdapter SPI
RSS Adapter
Generic Web Adapter
Inter Official Adapter
```

命令：

```bash
python -m club_news source test inter_official_news
```

输出：

```text
抓到10条

成功9条
失败1条
```

---

## Phase 3：Normalize + Deduplicate

完成：

```text
URL清洗
正文清洗
hash去重
标题去重
```

验收：

同一篇新闻不同 UTM：

```text
只保留1条
```

---

## Phase 4：分类与聚类

完成：

```text
Category Classifier
Entity Extraction
Candidate Clustering
AI Cluster Review
```

验收：

```text
10篇 Player A 转会报道
```

聚合：

```text
1 Story
```

但：

```text
Player A训练受伤
```

不能聚进去。

---

## Phase 5：Origin + Fact

完成：

```text
原始出处识别
记者词典
Fact Extraction
冲突检测
```

验收：

四个媒体转载 Romano：

```text
independent_source_count = 1
```

---

## Phase 6：Scoring

完成：

```text
Confidence
Importance
Publishing Threshold
```

单测覆盖：

```text
官方
双权威记者
单一媒体
普通传闻
未知来源
冲突来源
```

---

## Phase 7：Report

完成：

```text
DailyReport JSON

Markdown

HTML
```

Codex 只负责：

```text
内容表达
```

格式由程序控制。

---

## Phase 8：Image + Scheduling

完成：

```text
HTML新闻卡片
Playwright截图

daily job

lock

execution report
```

最终：

```bash
python -m club_news run --club inter
```

完整跑通。

---

# 63. 第一条给 Codex 的开发任务

建议现在把下面内容交给 Codex：

```text
请基于现有项目上下文开始实现 Phase 1。

目标：
建立国际米兰每日新闻自动生产系统的项目基础框架。

技术要求：

1. Python。
2. 使用 src layout。
3. 使用 Typer 提供 CLI。
4. 使用 Pydantic 定义领域配置模型。
5. 使用 YAML 保存俱乐部及信源配置。
6. 使用 SQLAlchemy + SQLite。
7. 不引入 Web 后台。
8. 不引入 Redis、Celery、Kafka、LangChain。
9. 代码必须采用类型标注。
10. 所有核心功能必须有 pytest 测试。

实现以下内容：

A. 项目结构

src/club_news/

包含：

config
domain
sources
pipeline
storage
jobs
ai
render

B. 配置模型

实现：

ClubConfig
SourceConfig
ReporterConfig
AppConfig

C. 国际米兰配置

创建：

config/clubs.yaml

至少包含：

id=inter

name:
  zh=国际米兰
  en=Inter Milan
  official=FC Internazionale Milano

aliases

timezone=Europe/Rome

lookback_hours=30

D. 数据库

初始化：

club_news.db

至少创建：

news_items
stories
facts
job_runs
source_runs

注意：
数据库模型应预留后续 StorySource 和 FactSource。

E. CLI

至少支持：

python -m club_news --help

python -m club_news config validate

python -m club_news db init

python -m club_news db status

F. 输出

创建：

outputs/
data/

G. 测试

至少覆盖：

配置加载
错误配置
SQLite初始化
CLI

不要实现真正的新闻采集。

完成以后：

1. 运行测试；
2. 输出项目树；
3. 输出所有CLI示例；
4. 输出本阶段已完成和未完成的内容；
5. 不要自动开始 Phase 2。
```

---

# 64. Phase 1 验收标准

你不要只看：

> Codex 说完成了。

自己执行：

```bash
pytest
```

必须通过。

然后：

```bash
python -m club_news --help
```

再：

```bash
python -m club_news config validate
```

应该：

```text
✓ app.yaml valid
✓ clubs.yaml valid
✓ sources.yaml valid
✓ reporters.yaml valid
```

然后：

```bash
python -m club_news db init
```

：

```text
SQLite initialized:
data/club_news.db
```

---

# 65. Phase 2 给 Codex 的任务

Phase 1 完成后：

```text
实现 Phase 2：Source Framework。

本阶段只做新闻采集，不允许提前实现：
Story
Fact
AI写稿
日报

实现：

1. SourceAdapter 抽象接口。

2. SourceRegistry。

3. RSSSourceAdapter。

4. GenericWebSourceAdapter。

5. InterOfficialSourceAdapter。

6. SourceTest CLI。

命令：

python -m club_news source list

python -m club_news source test inter_official_news

python -m club_news collect --club inter

NewsItem 至少包含：

id
club_id
source_id
source_name
title
url
canonical_url
published_at
collected_at
author
language
summary
content
image_url

要求：

1. 单个 Source 失败不能导致全部任务失败。
2. HTTP 必须有 timeout。
3. 必须有 User-Agent。
4. 必须做重试，但限制次数。
5. 必须支持 since 时间。
6. 采集结果写入 SQLite。
7. canonical URL 必须去掉跟踪参数。
8. 重复 canonical_url 不重复插入。
9. 所有 Adapter 必须可单元测试。
10. 测试不得依赖真实互联网，可用 fixture/mock。

国际米兰第一批只启用：

Inter Official
FCInterNews

其他 Source 暂时只配置 enabled=false。

完成后不要继续 Phase 3。
```

---

# 66. 为什么第一批只启用两个 Source

因为第一阶段最重要的是：

> 验证 Pipeline。

不是：

> 信源覆盖率。

如果一开始：

```text
官网
RSS
Sky
Romano
X
Instagram
NewsNow
FCInter1908
Football Italia
YouTube
```

一起调：

出现问题时很难判断是：

```text
采集框架
解析规则
反爬
时间格式
社媒API
HTML结构
```

哪个错了。

正确方式：

```text
Inter Official
+
FCInterNews RSS
```

跑通。

然后：

```text
+ Football Italia

+ FCInter1908

+ Sky

+记者

+社媒

+Web Search
```

逐个加。

---

# 67. MVP 完成后的真正验收

不是：

```text
程序运行成功
```

而是连续跑：

```text
7~14天
```

观察下面指标。

---

## 采集指标

```text
Source Success Rate

Article Fetch Success Rate

每日采集数量
```

---

## 数据质量

```text
Duplicate Rate

Story Cluster Accuracy

Original Source Accuracy
```

---

## AI质量

```text
Fact Precision

Hallucination Count

Source Attribution Accuracy
```

---

## 新闻质量

```text
重大新闻遗漏

重复新闻

过期新闻

错误新闻

低价值新闻占比
```

---

# 68. 建议建立人工评测表

每天花 2~5 分钟：

```text
今日真实重要新闻数量

系统找到多少

漏掉多少

错误多少

重复多少

事实错误多少

新闻排序是否合理
```

例如：

```text
Date: 2026-08-10

重要新闻：
8

捕获：
7

遗漏：
1

错误：
0

重复：
1

事实错误：
0
```

计算：

```text
Recall

Precision

Duplicate Rate
```

否则你很难判断系统是在：

> “稳定运行”

还是：

> “稳定制造低质量内容”。

---

# 69. 第一阶段最重要的五个质量目标

推荐先定：

```text
重大新闻召回率
>= 90%

严重事实错误
= 0

重复 Story
< 5%

无来源事实
= 0

Daily Job 成功率
>= 95%
```

这五个指标比：

```text
用了什么大模型
```

重要得多。

---

# 70. 最终 MVP 的完整形态

```text
                Cron / Codex Task
                       │
                       ▼
                DailyJob(inter)
                       │
                       ▼
                  SourceManager
                       │
       ┌───────────────┼───────────────┐
       │               │               │
 Inter Official   FCInterNews      Other Sources
       │               │               │
       └───────────────┼───────────────┘
                       ▼
                    NewsItem
                       │
                  Normalize
                       │
                  Deduplicate
                       │
                       ▼
                 Origin Resolver
                       │
                       ▼
                 Story Cluster
                       │
                       ▼
                  Fact Ledger
                       │
                       ▼
                  Verification
                       │
                       ▼
              Confidence Scoring
                       │
                       ▼
              Importance Scoring
                       │
                       ▼
                 Story Selector
                       │
                       ▼
              Structured DailyReport
                       │
              ┌────────┼─────────┐
              ▼        ▼         ▼
             MD       HTML      JSON
                        │
                        ▼
                  HTML/CSS Card
                        │
                        ▼
                      PNG
```

---

# 71. 一个非常重要的原则

这个项目以后无论扩展多大，都建议坚持：

```text
AI 不是数据库
AI 不是事实源
AI 不是爬虫
AI 不是调度器
```

AI 只负责：

```text
语义判断
信息抽取
文本理解
语言生成
```

而：

```text
数据
来源
时间
URL
关系
状态
可信度
任务执行
```

全部由程序管理。

这样最终做出来的才是一套真正可长期运行的：

> **AI 新闻生产系统**

而不是：

> “每天让 ChatGPT 搜一下新闻。”
