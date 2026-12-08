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

本地控制台的「配置中心 → 模型 API」列出默认模型、已保存的连接、密钥配置状态和各连接当前的用途。

1. 点击「新增连接」，填写 OpenAI 兼容 API 地址、模型名和密钥环境变量名。需要验证时使用「测试连接」，再点「保存连接」。
2. 在「处理环节与模型分配」为「翻译与润色」「公众号审稿」选择连接，点「保存任务分配」；「备用审稿」可选择另一连接或默认 API，只有主模型技术或输出校验失败时接手，不能绕过已确认的重大问题。选择「默认模型」表示沿用 `config/ai.yaml`。事件选稿和策略校准使用默认模型。

连接与任务分配写入 `config/ai-models.yaml`。密钥值由服务端 `*_API_KEY` 环境变量提供。

「单次请求输出上限」用于限制模型回答和推理 token；模型上下文还包含输入。已知 API 地址和模型按其同步接口校验输出预算。默认 OpenAI 兼容模型的输出预算可以单独保存到 `ai-models.yaml`，覆盖 `ai.yaml` 中的默认值。翻译和审稿继续按任务构造输入，扩大输出预算不会扩大每批材料的字符预算。

### 用 Gemini 审稿

使用 Google AI Studio 发放的 Gemini API 密钥。在项目本地 `.env` 里配置 `GEMINI_API_KEY` 后重启 Web 服务。新增 OpenAI 兼容连接，将 API 地址设为 `https://generativelanguage.googleapis.com/v1beta/openai/`，密钥环境变量名设为 `GEMINI_API_KEY`，模型填写该项目可用的 Gemini 模型 ID。保存前可用「测试连接」验证 JSON 响应。只切换「公众号审稿」即可沿用原有翻译连接。模型可用性及 API 配额见 [Google Gemini API 文档](https://aistudio.google.com/docs/models)。

公众号审核规则位于 `config/prompts.yaml` 的 `wechat.review.v1` 和 `wechat.review.confirm.v1`，审核任务只支持 OpenAI 兼容 API。启用前可用固定 Edition 运行 `club-news wechat review <edition-id>`。

```powershell
uv run club-news edit --club inter
uv run club-news run --club inter --date 2026-08-11
```

`edit`只重做逐篇中文编辑；run在rank后执行edit，并在report内部执行事件语义选稿与必要的合写。启用config/coverage.yaml时需openai_compat或codex后端，Mock不提供语义选稿。主体/归属/时间表达等要求不等于全面自动事实核验，边界见[采编到公众号草稿指南](onboarding/09-system-operation-and-adjustment-guide.md)。注意：密钥只从环境变量读取，任何情况下不得写入配置文件或提交 Git。

## Prompt 注册表（Phase 12 已实现）

中文润色系统 Prompt 已迁入 `config/prompts.yaml`（`polish.zh.v1`），声明用途、输入/输出 Schema、允许 Fact 状态、Provider 要求与降级策略；Provider 代码仅保留回退默认值。后续新 Prompt 按同一 Schema 追加版本即可，不改变当前 `ai.yaml` 用法，详见 `docs/design/modular-editorial-platform.md`。
