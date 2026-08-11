# Source Dossier 模板

## 基本信息

- Source ID：
- 名称：
- 拥有方：
- 首页/Feed/API：
- 类型：RSS / API / HTML / Social / Search
- 验证日期与验证人：
- 候选发现方式：人工 / 文章引用 / 外链 / Reporter / Search / Social
- 候选证据 URL：
- Candidate 状态：Discovered / Profiled / DossierPending / TechnicalTested / Approved / Rejected

## 合规与使用边界

- ToS 链接与摘要：
- robots.txt 链接与相关规则：
- 个人/商业使用许可：
- 允许保存的内容：元数据 / 摘要 / 全文 / 图片：
- 引用与署名要求：
- 联系/授权记录：

## 技术验证

- 列表/Feed 入口：
- 详情入口：
- 是否需要 JavaScript：
- 分页/游标：
- 时区与日期格式：
- 稳定 ID：
- ETag/Last-Modified：
- 建议频率、并发、timeout、重试：
- User-Agent 要求：
- 典型成功 fixture：
- 典型失败 fixture：

## 字段映射

| 原字段/选择器 | NewsItem 字段 | 必填 | 异常策略 |
| --- | --- | --- | --- |
|  |  |  |  |

## 质量与风险

- 历史稳定性：
- 转载/原始来源特征：
- 反爬/封禁风险：
- 内容误导风险：
- 是否 required Source：
- 启用结论：Enabled / Disabled / Pending

## Discovery 审批记录（自动发现候选适用）

- 是否识别到稳定 Origin/Reporter：
- 原创 Story/Claim 样本：
- 转载率/来源不明率：
- 比现有来源更早且最终可核验的样本：
- 健康度观察窗口与结果：
- 人工批准人、日期与理由：

自动发现只能填写 Candidate 和 Dossier 草稿；未达到 Approved 并完成 Git 配置变更前，不得进入生产采集。
