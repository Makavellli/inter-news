# AI 中文润色 Provider 配置

中文翻译/润色通过 `config/ai.yaml` 选择后端，支持三种模式：

| provider | 说明 | 成本 |
| --- | --- | --- |
| `mock` | 离线占位，不翻译 | 免费 |
| `codex` | Codex CLI（ChatGPT 配额） | Codex 配额 |
| `openai_compat` | OpenAI 兼容 API（DeepSeek/Kimi/OpenAI 等） | 各平台 API 费用 |

## 使用 DeepSeek（当前默认 `deepseek-chat`）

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

## Prompt 注册表（Phase 12 已实现）

中文润色系统 Prompt 已迁入 `config/prompts.yaml`（`polish.zh.v1`），声明用途、输入/输出 Schema、允许 Fact 状态、Provider 要求与降级策略；Provider 代码仅保留回退默认值。后续新 Prompt 按同一 Schema 追加版本即可，不改变当前 `ai.yaml` 用法，详见 `docs/design/modular-editorial-platform.md`。
