# AI 中文润色 Provider 配置

中文翻译/润色通过 `config/ai.yaml` 选择后端，支持三种模式：

| provider | 说明 | 成本 |
| --- | --- | --- |
| `mock` | 离线占位，不翻译 | 免费 |
| `codex` | Codex CLI（ChatGPT 配额） | Codex 配额 |
| `openai_compat` | OpenAI 兼容 API（DeepSeek/Kimi/OpenAI 等） | 各平台 API 费用 |

## 使用 DeepSeek

```yaml
provider: openai_compat
target_language: zh-CN
openai_compat:
  base_url: https://api.deepseek.com
  api_key_env: DEEPSEEK_API_KEY
  model: deepseek-chat
```

环境变量：`DEEPSEEK_API_KEY=sk-...`（不写入 Git）。

## 使用 Kimi（Moonshot）

```yaml
provider: openai_compat
openai_compat:
  base_url: https://api.moonshot.cn/v1
  api_key_env: MOONSHOT_API_KEY
  model: moonshot-v1-8k
```

环境变量：`MOONSHOT_API_KEY=sk-...`。

## 使用 Codex CLI（ChatGPT 配额）

```yaml
provider: codex
codex:
  command: codex
  model: null
```

要求本机已登录 `codex`，且允许 `codex exec` 非交互运行。

## 切换与验证

```powershell
uv run club-news edit --club inter
uv run club-news run --club inter --date 2026-08-11
```

`edit` 只重做中文润色；`run` 会在 `score` 后自动执行 `edit`。注意：密钥只从环境变量读取，任何情况下不得写入配置文件或提交 Git。

## Phase 12+ Prompt 治理规划

当前系统 Prompt 仍在中文润色 Provider 代码中，`config/prompts.yaml` 尚无业务注册。Phase 12 计划引入 Prompt Registry，保存 Prompt ID/版本、输入输出 Schema、允许的 Fact 状态、Provider 能力、超时、成本和回归样本。该规划不改变当前 `ai.yaml` 用法，详见 `docs/design/modular-editorial-platform.md`。
