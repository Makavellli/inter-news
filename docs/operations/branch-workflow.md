# 分支与运行版本管理

适用于本项目的日常维护，2026-12-08 起采用 `main` 加短期开发分支的方式。

## 分支职责

| 分支 | 用途 | 合入规则 |
| --- | --- | --- |
| `main` | 已验证的集成版本，本机日常运行基线 | 功能和修复验证后合入；文档维护可独立提交 |
| `codex/feat-<主题>` | 单项新功能 | 从 main 创建，完成测试后合回 main |
| `codex/fix-<主题>` | 普通缺陷或紧急修复 | 从 main 创建，补齐回归验证后合回 main |
| `codex/docs-<主题>` | 成组的说明、设计和运维文档修改 | 核对实际实现及链接后合回 main |
| `codex/exp-<主题>` | 模型、选稿或其他探索性实验 | 独立目录和数据验证，选定结果再合入，不作为日常运行版本 |
| `dependabot/*` | 依赖或 CI 工具升级提案 | 检查变更和兼容性，测试通过后合入 main |

不增加长期 `develop` 分支，也不提前创建尚无具体任务的分支。每个开发分支只承担一个明确任务，合入后停止继续堆积新功能。

## 已有分支如何处理

2026-12-08，本地 `main` 通过快进合并接收 `codex/ui-management-console` 的全部提交，功能代码基线为 `070e752`。本次整理不修改已有功能代码。

- `codex/ui-management-console`：公众号、控制台等开发结果已全部包含在 main，保留作历史参考；后续任务另开短期分支。
- `codex/docs-modular-editorial-plan`：原有模块化采编与实验模式阶段的结果已被当前 main 包含，保留作历史参考。
- 已有独立 worktree 和远端分支保留；分支删除另行清理，不能通过强制删除掩盖未合入的提交。

本地合并与远端同步是两个动作。查看 `git branch -vv` 可核对本地和远端跟踪分支的差异；同步远端前先 fetch 核对，不强制覆盖他人的提交。

## 开发流程

1. 确认 main 的工作区干净，并核对远端提交。
2. 从 main 创建对应短期分支，优先在独立 worktree 开发，保留本目录作为运行目录。
3. 完成代码、测试和相关文档；密钥、数据库、缓存及生成产物不纳入提交。
4. 按修改范围执行检查。Python 修改运行 Ruff、mypy、pytest 和 pre-commit；前端修改运行 lint、测试和构建。
5. 将验证过的提交合回 main，并核对合入内容。提交保持线性时使用快进合并；发生分叉时通过 PR 或明确的合并处理，不强制重置 main。
6. 从 main 更新运行环境和前端构建，重启原来正在运行的服务，并核对健康检查与版本提交。

独立工作目录示例，路径按本机实际情况调整：

```powershell
git worktree add -b codex/fix-draft-retry ..\inter-news-draft-retry main
```

运行目录中的 main 可以持续用于日常业务，开发目录检出自己的分支。开发目录须单独配置 `CLUB_NEWS_DATA_DIR`、`CLUB_NEWS_OUTPUT_DIR` 或 `CLUB_NEWS_DATABASE_URL`，关闭自动上传草稿，保持 `publish_mode: draft`；不要共用生产数据库、复制生产 `.env` 后直接运行实验。

`run --dry-run` 仍可能访问信源和调用模型。纯本地预览使用 `wechat preview`；默认测试依赖 fixture/mock，不访问真实互联网。

完成开发后的本地快进合并示例：

```powershell
git switch main
git merge --ff-only codex/fix-draft-retry
```

如果快进合并失败，先检查分叉和未提交改动，不改用 `reset --hard` 或强推绕过。

## 运行版本核对

同一工作目录一次只检出一个分支。Python 进程会缓存已加载模块，前端页面使用已构建的静态文件，因此切分支后需要重新构建并重启原服务。

```powershell
git branch --show-current
git log -1 --oneline
git status --short
uv sync --dev
Push-Location web
npm run build
Pop-Location
uv run club-news web --no-open
```

在本项目运行目录中，预期分支为 main。已有服务运行时先正常停止，再启动替换；原来停止的服务可以保持停止，下一次启动使用 main。不要在正在处理业务的同一目录切到实验分支。

Web 健康检查为 `http://127.0.0.1:8765/api/v1/health`。该接口当前不返回 Git 分支或提交号；运行基线须结合启动目录中的上述 Git 命令核对，不把进程 instance_id 当作提交号。

main 上发现回归时，从 main 开修复分支；需要撤回代码则使用可审计的 revert 提交，验证后合入。Git 代码回退不等同于 SQLite Schema 回退，数据库升级和恢复仍按运行手册执行。
