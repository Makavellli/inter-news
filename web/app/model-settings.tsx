import { FormEvent, useCallback, useEffect, useRef, useState } from "react";

type ModelConnection = {
  base_url: string;
  model: string;
  api_key_env: string;
  timeout_seconds: number;
  temperature: number;
  max_tokens: number;
};

type Assignments = {
  translation_connection: string | null;
  review_connection: string | null;
  review_fallback_connection: string | null;
  review_additional_fallbacks: string[];
  wechat_review: "off" | "observe" | "enforce" | "auto_edit";
};

type TokenLimits = { context_tokens: number; output_tokens: number };

type Settings = Assignments & {
  version: string;
  connections: Record<string, ModelConnection>;
  credentials: Record<string, boolean>;
  default_model: string;
  default_provider: string;
  default_credential: boolean;
  default_max_tokens?: number | null;
  default_token_limits?: TokenLimits | null;
  model_token_limits?: Record<string, Record<string, TokenLimits>>;
  fallback_output_token_limit?: number;
  available_review_modes?: Assignments["wechat_review"][];
};

type Request = <T>(path: string, init?: RequestInit) => Promise<T>;
type Health = { instance_id?: string; restart_available?: boolean };
type Editor = { originalName: string | null; name: string; connection: ModelConnection };
const endpoint = "/api/v1/config/models";
const newConnection: ModelConnection = {
  base_url: "", model: "", api_key_env: "", timeout_seconds: 120,
  temperature: 0.3, max_tokens: 8192,
};
const tasks = [
  { key: "translation_connection", label: "翻译与润色", description: "翻译原文、润色中文和撰写归并稿。" },
  { key: "review_connection", label: "公众号审稿", description: "上传草稿前检查正文及分享卡片。" },
  { key: "review_fallback_connection", label: "备用审稿", description: "主审技术失败时依次接手，保留每次审核记录。" },
] as const;

const reviewModes = {
  auto_edit: "自动修订并复审后推送",
  enforce: "拦截严重问题与审核失败",
  observe: "仅记录审核结果",
  off: "仅手动审核",
};

function getAssignments(settings: Settings): Assignments {
  return {
    translation_connection: settings.translation_connection,
    review_connection: settings.review_connection,
    review_fallback_connection: settings.review_fallback_connection ?? null,
    review_additional_fallbacks: settings.review_additional_fallbacks ?? [],
    wechat_review: settings.wechat_review,
  };
}

function errorMessage(error: unknown) {
  const message = error instanceof Error ? error.message : String(error);
  try {
    const payload = JSON.parse(message);
    return typeof payload.detail === "string" ? payload.detail : "请检查模型配置字段。";
  } catch {
    return message;
  }
}

function getTokenLimits(settings: Settings, baseUrl: string, model: string) {
  try {
    return settings.model_token_limits?.[new URL(baseUrl).hostname]?.[model];
  } catch {
    return undefined;
  }
}

function OutputTokens({ value, onChange, limits, fallback, disabled }: {
  value: number; onChange: (value: number) => void; limits?: TokenLimits;
  fallback: number; disabled?: boolean;
}) {
  const maximum = limits?.output_tokens ?? fallback;
  return <label>
    <span>单次请求输出上限（token）</span>
    <input type="number" min={64} max={maximum} value={value || ""} onChange={event => onChange(Number(event.target.value))} required disabled={disabled} />
    <small>{limits && `模型上下文 ${limits.context_tokens.toLocaleString("zh-CN")}，输入和输出共用。`}
      此连接可填至 {maximum.toLocaleString("zh-CN")}。
    </small>
  </label>;
}

function ConnectionFields({ editor, onChange, settings }: { editor: Editor; onChange: (value: Editor) => void; settings: Settings }) {
  const { name, connection } = editor;
  function update(fields: Partial<ModelConnection>) {
    onChange({ ...editor, connection: { ...connection, ...fields } });
  }

  return <div className="form-grid">
    <label><span>连接名称</span><input value={name} onChange={event => onChange({ ...editor, name: event.target.value })} required maxLength={48} placeholder="例如 备选审稿模型" /></label>
    <label><span>模型名称</span><input value={connection.model} onChange={event => update({ model: event.target.value })} required /></label>
    <label><span>API 地址</span><input type="url" placeholder="https://…" value={connection.base_url} onChange={event => update({ base_url: event.target.value })} required /></label>
    <label><span>密钥环境变量名</span><input placeholder="PROVIDER_API_KEY" value={connection.api_key_env} onChange={event => update({ api_key_env: event.target.value })} required />
      <small>在项目根目录的 .env 中填写实际密钥，保存后重启 Web 服务。</small>
    </label>
    <label><span>超时（秒）</span><input type="number" min={1} max={600} value={connection.timeout_seconds} onChange={event => update({ timeout_seconds: Number(event.target.value) })} required /></label>
    <OutputTokens value={connection.max_tokens} onChange={max_tokens => update({ max_tokens })}
      limits={getTokenLimits(settings, connection.base_url, connection.model)} fallback={settings.fallback_output_token_limit ?? 32768} />
  </div>;
}

export function ModelSettings({ request }: { request: Request }) {
  const [settings, setSettings] = useState<Settings | null>(null);
  const [assignments, setAssignments] = useState<Assignments | null>(null);
  const [editor, setEditor] = useState<Editor | null>(null);
  const [deletePending, setDeletePending] = useState(false);
  const [busy, setBusy] = useState(false);
  const [canRestart, setCanRestart] = useState(false);
  const [defaultOutput, setDefaultOutput] = useState<number | null>(null);
  const [message, setMessage] = useState("");
  const [error, setError] = useState("");
  const editorForm = useRef<HTMLFormElement>(null);
  const editing = editor !== null;

  const reload = useCallback(async () => {
    setBusy(true);
    setError("");
    setMessage("");
    try {
      const [current, health] = await Promise.all([
        request<Settings>(endpoint), request<Health>("/api/v1/health"),
      ]);
      setCanRestart(Boolean(health.restart_available));
      setSettings(current);
      setAssignments(getAssignments(current));
      setDefaultOutput(current.default_max_tokens ?? null);
      setEditor(null);
      setDeletePending(false);
    } catch (reason) {
      setError(errorMessage(reason));
    } finally {
      setBusy(false);
    }
  }, [request]);

  useEffect(() => { void reload(); }, [reload]);
  useEffect(() => {
    if (!editing) return;
    editorForm.current?.scrollIntoView({ block: "nearest" });
    editorForm.current?.querySelector("input")?.focus({ preventScroll: true });
  }, [editing]);

  function openEditor(name: string | null) {
    const connection = name === null ? newConnection : settings?.connections[name];
    if (!connection) return;
    setEditor({ originalName: name, name: name ?? "", connection });
    setDeletePending(false);
    setMessage("");
    setError("");
  }

  async function save(changes: Assignments, connections: Settings["connections"], defaultMaxTokens?: number) {
    if (!settings) return null;
    setBusy(true);
    setError("");
    setMessage("");
    try {
      const saved = await request<Settings>(endpoint, {
        method: "POST",
        body: JSON.stringify({ version: settings.version, connections, ...changes, default_max_tokens: defaultMaxTokens }),
      });
      setSettings(saved);
      return saved;
    } catch (reason) {
      setError(errorMessage(reason));
      return null;
    } finally {
      setBusy(false);
    }
  }

  async function saveConnection(remove = false) {
    if (!settings || !assignments || !editor) return;
    const { originalName, connection } = editor;
    const name = editor.name.trim();
    if (!remove && (!name || (name !== originalName && Object.hasOwn(settings.connections, name)))) {
      setError("请输入一个未使用的连接名称。");
      return;
    }
    const entries = Object.entries(settings.connections).filter(([key]) => key !== originalName);
    if (!remove) entries.push([name, connection]);
    const connections = Object.fromEntries(entries);
    function remap(current: Assignments): Assignments {
      const replace = (value: string | null) => originalName !== null && value === originalName
        ? (remove ? null : name) : value;
      return {
        ...current,
        translation_connection: replace(current.translation_connection),
        review_connection: replace(current.review_connection),
        review_fallback_connection: replace(current.review_fallback_connection),
        review_additional_fallbacks: replace(current.review_fallback_connection)
          ? current.review_additional_fallbacks.map(replace).filter((v): v is string => !!v) : [],
      };
    }
    const saved = await save(remap(getAssignments(settings)), connections);
    if (!saved) return;
    setAssignments(remap(assignments));
    setEditor(null);
    setDeletePending(false);
    setMessage(remove ? `已移除「${originalName}」。` : `已保存「${name}」。可在下方选择使用它的处理环节。`);
  }

  async function testConnection() {
    if (!editor) return;
    setBusy(true);
    setError("");
    setMessage("");
    try {
      await request(`${endpoint}/test`, { method: "POST", body: JSON.stringify(editor.connection) });
      setMessage(`${editor.connection.model} 已通过 JSON 连接测试。`);
    } catch (reason) {
      setError(errorMessage(reason));
    } finally {
      setBusy(false);
    }
  }

  async function saveAssignments(event: FormEvent) {
    event.preventDefault();
    if (!settings || !assignments) return;
    const saved = await save(assignments, settings.connections);
    if (!saved) return;
    setAssignments(getAssignments(saved));
    setMessage("任务分配已保存，新操作将使用所选模型。");
  }

  async function saveDefaultOutput(event: FormEvent) {
    event.preventDefault();
    if (!settings || defaultOutput === null) return;
    const saved = await save(getAssignments(settings), settings.connections, defaultOutput);
    if (saved) setMessage("默认模型的输出上限已保存。");
  }

  async function restartWeb() {
    const saved = settings?.connections[editor?.originalName ?? ""];
    const connectionChanged = editor && (editor.name !== editor.originalName ||
      JSON.stringify(editor.connection) !== JSON.stringify(saved));
    if ((connectionChanged || assignmentChanged || defaultOutputChanged) && !window.confirm("重启前尚有未保存的设置。确定丢弃这些修改并重启？")) return;
    setBusy(true);
    setError("");
    setMessage("正在重启 Web 服务，页面会自动重新连接…");
    try {
      const previous = await request<Health>("/api/v1/runtime/restart", { method: "POST" });
      const deadline = Date.now() + 30_000;
      while (Date.now() < deadline) {
        await new Promise(resolve => window.setTimeout(resolve, 1000));
        const health = await request<Health>("/api/v1/health", {
          cache: "no-store", signal: AbortSignal.timeout(2000),
        }).catch(() => null);
        if (health?.instance_id && health.instance_id !== previous.instance_id) {
          await reload();
          setMessage("Web 服务已重启，密钥状态已更新。");
          return;
        }
      }
      setError("30 秒内未检测到 Web 服务重启完成，请查看启动窗口中的日志。");
    } catch (reason) {
      setError(errorMessage(reason));
    } finally {
      setBusy(false);
    }
  }

  if (!settings || !assignments) {
    return error ? <div><p role="alert" className="bad">{error}</p><button onClick={() => void reload()} disabled={busy}>重新加载</button></div> : <p>正在读取模型配置…</p>;
  }

  const options = Object.entries(settings.connections);
  const assignmentChanged = Object.keys(assignments).some(key =>
    JSON.stringify(settings[key as keyof Assignments]) !== JSON.stringify(assignments[key as keyof Assignments]));
  const defaultOutputChanged = defaultOutput !== (settings.default_max_tokens ?? null);
  const defaultLabel = `默认模型 · ${settings.default_model}`;
  const availableModes = settings.available_review_modes ?? ["enforce", "observe", "off"];
  const tasksUsing = (name: string | null): string[] => tasks
    .filter(({ key }) => settings[key] === name && (key !== "review_connection" || settings.wechat_review !== "off"))
    .map(({ label }) => label);
  const defaultUses = [...tasksUsing(null).filter(label => label !== "备用审稿"), "事件选稿", "策略校准"];
  if (settings.review_fallback_connection === "$default") defaultUses.push("备用审稿");
  if (settings.review_connection === null && settings.wechat_review === "off") defaultUses.push("公众号审稿（手动）");

  return <div className="model-settings">
    {(message || error) && <div className={error ? "model-feedback error" : "model-feedback"} role={error ? "alert" : "status"}>
      <span>{error || message}</span>{error && <button disabled={busy} onClick={() => void reload()}>重新加载</button>}
    </div>}

    <section aria-labelledby="model-connections-heading">
      <header className="model-section-heading">
        <h3 id="model-connections-heading">已保存的连接</h3>
        <div className="action-bar">
          {canRestart && <button type="button" onClick={() => void restartWeb()} disabled={busy}>重启 Web 服务</button>}
          <button type="button" onClick={() => openEditor(null)} className="primary" disabled={busy}>新增连接</button>
        </div>
      </header>
      <ul className="model-connections">
        <li>
          <div className="model-connection-summary">
            <div><strong>默认模型</strong><small>{settings.default_model} · {settings.default_provider}</small></div>
            {settings.default_provider === "openai_compat" && <span className={settings.default_credential ? "model-credential ready" : "model-credential"}>{settings.default_credential ? "密钥已配置" : "密钥未配置"}</span>}
          </div>
          <div className="model-uses" aria-label="当前用途">{defaultUses.map(label => <span key={label}>{label}</span>)}</div>
          {defaultOutput !== null && <form className="model-default-output" onSubmit={saveDefaultOutput}>
            <OutputTokens value={defaultOutput} onChange={setDefaultOutput} disabled={busy}
              limits={settings.default_token_limits ?? undefined} fallback={settings.fallback_output_token_limit ?? 32768} />
            <button type="submit" disabled={busy || !defaultOutputChanged}>保存默认模型上限</button>
          </form>}
        </li>
        {options.map(([name, connection]) => {
          const uses = tasksUsing(name);
          if (settings.wechat_review === "off" && settings.review_connection === name) uses.push("公众号审稿（手动）");
          return <li key={name}>
            <div className="model-connection-summary">
              <div><strong>{name}</strong><small>{connection.model}</small></div>
              <span className={settings.credentials[name] ? "model-credential ready" : "model-credential"}>{settings.credentials[name] ? "密钥已配置" : "密钥未配置"}</span>
            </div>
            <small className="model-endpoint">{connection.base_url}</small>
            <small>当前输出上限 {connection.max_tokens.toLocaleString("zh-CN")} token</small>
            <div className="model-connection-footer">
              <div className="model-uses" aria-label="当前用途">{uses.length ? uses.map(label => <span key={label}>{label}</span>) : <small>未分配</small>}</div>
              <button type="button" onClick={() => openEditor(name)} disabled={busy}>编辑<span className="model-visually-hidden">{name}</span></button>
            </div>
          </li>;
        })}
      </ul>
    </section>

    {editor && <form className="model-editor" ref={editorForm} onSubmit={event => { event.preventDefault(); void saveConnection(); }}>
      <h3>{editor.originalName === null ? "新增连接" : `编辑连接 · ${editor.originalName}`}</h3>
      <ConnectionFields editor={editor} onChange={setEditor} settings={settings} />
      {deletePending && <p>移除后，使用这个连接的任务将切回默认模型。</p>}
      <div className="action-bar">
        <button type="button" onClick={() => { setEditor(null); setDeletePending(false); }} disabled={busy}>取消</button>
        <button type="button" onClick={() => void testConnection()} disabled={busy || !editor.connection.model || !editor.connection.base_url || !editor.connection.api_key_env}>测试连接</button>
        {editor.originalName !== null && (deletePending
          ? <button type="button" className="danger" onClick={() => void saveConnection(true)} disabled={busy}>确认移除</button>
          : <button type="button" onClick={() => setDeletePending(true)} disabled={busy}>移除连接</button>)}
        <button type="submit" className="primary" disabled={busy}>保存连接</button>
      </div>
    </form>}

    <form className="model-tasks" onSubmit={saveAssignments} aria-labelledby="model-tasks-heading">
      <h3 id="model-tasks-heading">处理环节与模型分配</h3>
      {tasks.map(({ key, label, description }) => {
        const current = settings[key];
        return <div className="model-task-row" key={key}>
          <div><strong>{label}</strong><small>{description}</small><span className="model-current">当前使用 · {key === "review_fallback_connection" ? (current === "$default" ? defaultLabel : current ?? "未启用") : current ?? defaultLabel}</span></div>
          <label><span>分配给{label}的连接</span>
            <select value={assignments[key] ?? ""} onChange={event => setAssignments({ ...assignments, [key]: event.target.value || null,
              ...(key === "review_fallback_connection" && !event.target.value && { review_additional_fallbacks: [] }) })} disabled={busy}>
              <option value="">{key === "review_fallback_connection" ? "未启用备用模型" : defaultLabel}</option>
              {key === "review_fallback_connection" && <option value="$default">{defaultLabel}</option>}
              {options.map(([name, connection]) => <option value={name} key={name}>{name} · {connection.model}</option>)}
            </select>
          </label>
        </div>;
      })}
      {assignments.review_fallback_connection && Array.from({ length: Math.min(3, assignments.review_additional_fallbacks.length + 1) }, (_, index) => (
        <div className="model-task-row" key={index}>
          <div><strong>备用审稿 {index + 2}</strong><small>仅在前一个接口发生技术故障时使用。</small></div>
          <label><span>第 {index + 2} 备用连接</span>
            <select disabled={busy} value={assignments.review_additional_fallbacks[index] ?? ""} onChange={event => {
              const next = [...assignments.review_additional_fallbacks];
              if (event.target.value) next[index] = event.target.value;
              else next.splice(index, 1);
              setAssignments({ ...assignments, review_additional_fallbacks: next });
            }}>
              <option value="">不使用此连接</option>
              {options.map(([name, connection]) => <option value={name} key={name}>{name} · {connection.model}</option>)}
            </select>
          </label>
        </div>
      ))}
      <div className="model-task-row">
        <div><strong>审核模式</strong><small>控制审核结果是否影响草稿上传。</small><span className="model-current">当前使用 · {reviewModes[settings.wechat_review]}</span></div>
        <label><span>选择模式</span>
          <select value={assignments.wechat_review} onChange={event => setAssignments({ ...assignments, wechat_review: event.target.value as Assignments["wechat_review"] })} disabled={busy}>
            {Object.entries(reviewModes).filter(([key]) => availableModes.includes(key as Assignments["wechat_review"])).map(([key, label]) => <option key={key} value={key}>{label}</option>)}
          </select>
        </label>
      </div>
      <div className="action-bar">
        <button type="submit" className="primary" disabled={busy || !assignmentChanged}>保存任务分配</button>
      </div>
    </form>
  </div>;
}
