## 变更内容

-

## 所属阶段

- [ ] 与 `ROADMAP.md` 的当前阶段一致
- [ ] 未提前实现后续阶段
- [ ] 清楚标注当前已实现、Proposed 规划与待确认内容，未把设计文档当成现成功能

## 验证

- [ ] `uv run ruff check src tests`
- [ ] `uv run ruff format --check src tests`
- [ ] `uv run mypy`
- [ ] `uv run pytest`
- [ ] 涉及 `web/` 时：`npm run lint && npm test`（在 `web/` 目录）

## 数据、来源与合规

- [ ] 未提交密钥、数据库、日志、缓存或生成内容
- [ ] 新增/修改信源已记录验证日期、许可/ToS/robots 与失败策略
- [ ] 新增事实或评分规则具有证据、测试或明确标记为待确认
- [ ] 新增模板/Prompt/信源/可靠度规则未绕过 Edition、Fact、Dossier 或人工审核边界
