import { FormEvent, useCallback, useEffect, useMemo, useState } from "react";
import { EditorialWorkflow, RankingExplanation } from "./editorial";
import { ModelSettings } from "./model-settings";

type Json = Record<string, any>;
type Section =
  | "overview"
  | "runs"
  | "content"
  | "editions"
  | "sources"
  | "transfers"
  | "matches"
  | "quality"
  | "config"
  | "wechat"
  | "operations";

const API_BASE = import.meta.env.VITE_API_BASE ?? "";
const now = new Date();
const today = `${now.getFullYear()}-${String(now.getMonth() + 1).padStart(2, "0")}-${String(now.getDate()).padStart(2, "0")}`;

const sections: Array<{ id: Section; label: string; glyph: string }> = [
  { id: "overview", label: "总览", glyph: "⌁" },
  { id: "runs", label: "运行与节点", glyph: "◇" },
  { id: "content", label: "内容工作台", glyph: "▤" },
  { id: "editions", label: "Edition 与产物", glyph: "▣" },
  { id: "wechat", label: "公众号草稿", glyph: "✉" },
  { id: "sources", label: "信源与发现", glyph: "◉" },
  { id: "transfers", label: "转会情报", glyph: "↗" },
  { id: "matches", label: "比赛与国家队", glyph: "⚽" },
  { id: "quality", label: "质量与实验", glyph: "⌁" },
  { id: "config", label: "配置中心", glyph: "⚙" },
  { id: "operations", label: "操作队列", glyph: "≡" },
];

async function api<T>(path: string, init?: RequestInit): Promise<T> {
  const response = await fetch(`${API_BASE}${path}`, {
    ...init,
    headers: {
      "Content-Type": "application/json",
      "X-Club-News-Actor": "local-admin",
      "X-Club-News-Role": "system_admin",
      ...(init?.headers ?? {}),
    },
  });
  if (!response.ok) {
    const body = await response.text();
    throw new Error(body || `HTTP ${response.status}`);
  }
  return response.json() as Promise<T>;
}

function shortId(value?: string | null) {
  return value ? value.slice(0, 8) : "—";
}

function fmtTime(value?: string | null) {
  if (!value) return "—";
  const parsed = new Date(value);
  return Number.isNaN(parsed.getTime()) ? value : parsed.toLocaleString("zh-CN", { hour12: false });
}

function statusClass(status?: string) {
  if (["success", "healthy", "done", "approved", "official", "pushed"].includes(status ?? "")) return "ok";
  if (["failed", "error", "unhealthy", "refuted", "verify_failed"].includes(status ?? "")) return "bad";
  if (["running", "queued", "partial_success", "degraded", "pending", "skipped", "unverified", "verifying", "push_uncertain"].includes(status ?? "")) return "warn";
  return "quiet";
}

function Status({ value }: { value?: string | null }) {
  return <span className={`status ${statusClass(value ?? undefined)}`}><i />{value === "skipped" ? "已跳过" : value === "unverified" ? "待核对" : value === "verifying" ? "正在回读验收" : value === "verify_failed" ? "远端内容不一致" : value === "push_uncertain" ? "等待远端对账" : value === "pushed" ? "已送达" : value ?? "unknown"}</span>;
}

function Empty({ children = "暂无数据" }: { children?: React.ReactNode }) {
  return <div className="empty">{children}</div>;
}

function Panel({ title, aside, children, className = "" }: { title: string; aside?: React.ReactNode; children: React.ReactNode; className?: string }) {
  return <section className={`panel ${className}`}><header><h3>{title}</h3>{aside}</header>{children}</section>;
}

function Metric({ label, value, tone = "blue", note }: { label: string; value: string | number; tone?: string; note?: string }) {
  return <article className={`metric ${tone}`}><span>{label}</span><strong>{value}</strong>{note && <small>{note}</small>}</article>;
}

function JsonBlock({ value }: { value: unknown }) {
  return <pre className="json-block">{JSON.stringify(value, null, 2)}</pre>;
}

function Overview({ dashboard, meta, onRun, onNavigate }: { dashboard: Json | null; meta: Json | null; onRun: () => void; onNavigate: (section: Section) => void }) {
  const run = dashboard?.latest_run;
  const counts = dashboard?.counts ?? {};
  const stages = dashboard?.stages ?? [];
  const stageById = new Map<string, Json>(stages.map((stage: Json) => [stage.stage, stage]));
  return <>
    <div className="hero-grid">
      <section className="hero-card">
        <div><p className="eyebrow">TODAY&apos;S EDITORIAL RUN</p><h2>今天的国米新闻流水线</h2><p>从原始信源到可追溯 Edition，所有事实、参数和节点状态都在同一条链路中。</p></div>
        <div className="hero-actions"><button className="primary" onClick={onRun}>启动完整流水线</button><button onClick={() => onNavigate("runs")}>查看运行详情</button></div>
        <div className="run-strip"><Status value={run?.status ?? "not_started"} /><span>Run {shortId(run?.id)}</span><span>{run?.started_at ? new Date(run.started_at).toLocaleString("zh-CN") : "今天尚未运行"}</span></div>
      </section>
      <section className="context-card"><p className="eyebrow">EDITORIAL CONTEXT</p><div className="context-orbit"><strong>{dashboard?.contexts?.[0]?.context_id ?? "regular_day"}</strong><span>{Math.round((dashboard?.contexts?.[0]?.weight ?? .5) * 100)}%</span></div><div className="context-list">{(dashboard?.contexts ?? []).slice(0, 4).map((row: Json) => <div key={row.id}><span>{row.label}</span><b style={{ width: `${row.weight * 100}%` }} /></div>)}</div></section>
    </div>
    <div className="metrics-grid">
      <Metric label="采集文章" value={counts.news_items ?? 0} tone="blue" note="NewsItem" />
      <Metric label="聚合事件" value={counts.stories ?? 0} tone="navy" note="Story" />
      <Metric label="可追溯事实" value={counts.facts ?? 0} tone="gold" note="Fact + Evidence" />
      <Metric label="今日排序" value={counts.ranked ?? 0} tone="cyan" note="RankDecision" />
      <Metric label="今日版本" value={counts.editions ?? 0} tone="green" note="EditionSpec" />
    </div>
    <Panel title="14 节点生产链" aside={<span className="hint">点击“运行与节点”查看完整输入输出</span>}>
      <div className="pipeline">{(meta?.stages ?? []).map((stage: Json, index: number) => { const actual = stageById.get(stage.id); return <div className={`stage ${statusClass((actual?.display_status ?? actual?.status))}`} key={stage.id}><span>{String(index + 1).padStart(2, "0")}</span><strong>{stage.label}</strong><small>{(actual?.display_status ?? actual?.status) ?? "pending"}</small></div> })}</div>
    </Panel>
    <div className="two-col">
      <Panel title="信源健康度">{dashboard?.source_health?.length ? <div className="rows">{dashboard.source_health.map((row: Json) => <div className="row" key={row.id}><div><strong>{row.source_id}</strong><small>新鲜度 {row.freshness_hours ?? "—"} h</small></div><Status value={row.status} /></div>)}</div> : <Empty />}</Panel>
      <Panel title="质量门槛">{dashboard?.quality ? <div className="quality-snapshot"><div><span>重大新闻召回率</span><strong>{(dashboard.quality.recall * 100).toFixed(0)}%</strong></div><div><span>严重事实错误</span><strong>{dashboard.quality.serious_errors}</strong></div><div><span>重复率</span><strong>{(dashboard.quality.duplicate_rate * 100).toFixed(1)}%</strong></div></div> : <Empty>尚未录入当日 Gold Set</Empty>}</Panel>
    </div>
  </>
}

function Runs({ runs, selected, onSelect, meta }: { runs: Json[]; selected: Json | null; onSelect: (id: string) => void; meta: Json | null }) {
  const actualMap = new Map<string, Json>((selected?.stages ?? []).map((row: Json) => [row.stage, row]));
  return <div className="workbench"><Panel title="运行历史" className="list-panel"><div className="rows">{runs.map(run => <button className={`row selectable ${selected?.run?.id === run.id ? "active" : ""}`} key={run.id} onClick={() => onSelect(run.id)}><div><strong>{run.trigger}</strong><small>{new Date(run.created_at).toLocaleString("zh-CN")} · {shortId(run.id)}</small></div><Status value={run.status} /></button>)}</div></Panel><div className="detail-stack"><Panel title={selected ? `Run ${shortId(selected.run.id)}` : "运行详情"} aside={selected && <Status value={selected.run.status} />}>{selected ? <><div className="detail-meta"><span>Club <b>{selected.run.club_id}</b></span><span>Config <b>{shortId(selected.run.config_hash)}</b></span><span>耗时 <b>{selected.run.finished_at && selected.run.started_at ? `${((new Date(selected.run.finished_at).getTime() - new Date(selected.run.started_at).getTime()) / 1000).toFixed(1)}s` : "—"}</b></span></div><div className="pipeline vertical">{(meta?.stages ?? []).map((stage: Json, index: number) => { const actual = actualMap.get(stage.id); return <details className={`stage-contract ${statusClass((actual?.display_status ?? actual?.status))}`} key={stage.id}><summary className="stage-line"><b>{index + 1}</b><div><strong>{stage.label}</strong><small>{stage.description}</small>{(actual?.stats?.skip_reason || actual?.error_message) && <small>{actual?.stats?.skip_reason || actual?.error_message}</small>}{actual?.status_note && <small>{actual.status_note}</small>}</div><span>{actual?.stats?.seconds ? `${actual.stats.seconds}s` : "—"}</span><Status value={(actual?.display_status ?? actual?.status) ?? "not_run"} /></summary><div className="contract-grid"><div><span>输入</span><strong>{stage.input_types.join(" · ") || "无固定输入"}</strong></div><div><span>输出</span><strong>{stage.output_types.join(" · ") || "无固定输出"}</strong></div><div><span>参数配置</span><strong>{stage.config_sections.join(" · ") || "运行参数"}</strong></div><div><span>副作用</span><strong>{stage.side_effects.join(" · ") || "无"}</strong></div></div><JsonBlock value={actual?.stats ?? { note: "该历史运行未记录更多节点统计" }} /></details> })}</div></> : <Empty>从左侧选择一次运行</Empty>}</Panel>{selected && <Panel title="SourceRun"><div className="rows compact">{selected.source_runs?.map((source: Json) => <div className="row" key={source.id}><div><strong>{source.source_id}</strong><small>采集 {source.fetched_count} 条 · attempt {source.attempt}</small></div><Status value={source.status} /></div>)}</div></Panel>}</div></div>
}

function Content({ stories, selected, onSelect, onAction, scope, onScopeChange, businessDate, editorial, ranking, edition }: { stories: Json[]; selected: Json | null; onSelect: (id: string) => void; onAction: (operation: string, params?: Json) => void; scope: string; onScopeChange: (value: string) => void; businessDate: string; editorial?: Json; ranking?: Json; edition?: Json }) {
  return <><EditorialWorkflow edition={edition} onAction={onAction} /><div className="workbench"><Panel title="Story 列表" className="list-panel" aside={<select className="scope-select" value={scope} onChange={event => onScopeChange(event.target.value)}><option value="publishable">可发布</option><option value="all">全部</option><option value="translated">已翻译</option><option value="hold">未发布</option></select>}><div className="rows">{stories.map(story => <button className={`story-row ${selected?.story?.id === story.id ? "active" : ""}`} key={story.id} onClick={() => onSelect(story.id)}><div className="story-title"><span className="row-head"><Status value={story.status} /><span className={`badge pl-${story.decision?.publish_level ?? "none"}`}>{story.decision?.publish_level ?? "—"}</span></span><strong>{story.title_zh || story.title}</strong><small>{story.classification?.category ?? "general"} · 发布 {fmtTime(story.published_at)} · 采集 {fmtTime(story.collected_at)} · 翻译 {story.edit_status}</small><small>confidence {story.decision ? story.decision.confidence.toFixed(2) : "—"}</small><small className={`edit-${story.edit_status ?? "raw"}`}>{story.edit_status ?? "raw"}</small></div><span>›</span></button>)}</div></Panel><div className="detail-stack">{selected ? <><Panel title={selected.story.title_zh || selected.story.title} aside={<Status value={selected.story.edit_status} />}><p className="body-copy">{selected.story.body_zh || selected.story.delta_summary || "暂无中文正文"}</p></Panel><div className="two-col"><Panel title="Fact 账本"><div className="rows compact">{selected.facts?.length ? selected.facts.map((fact: Json) => <div className="fact" key={fact.id}><Status value={fact.status} /><strong>{fact.statement}</strong><small>{selected.fact_evidence.filter((e: Json) => e.fact_id === fact.id).length} 条证据</small></div>) : <Empty />}</div></Panel><Panel title="来源链"><div className="rows compact">{selected.news_items?.map((item: Json) => <a className="source-link" href={item.url} target="_blank" rel="noreferrer" key={item.id}><strong>{item.source_id}</strong><span>{item.title}</span><small>{item.author || "未知作者"}</small></a>)}</div></Panel></div><Panel title="决策与排序"><div className="decision-grid"><div><span>Confidence</span><strong>{selected.decision?.confidence?.toFixed(2) ?? "—"}</strong></div><div><span>Importance</span><strong>{selected.decision?.importance?.toFixed(0) ?? "—"}</strong></div><div><span>Publish level</span><strong>{selected.decision?.publish_level ?? "—"}</strong></div><div><span>Category</span><strong>{selected.classification?.category ?? "—"}</strong></div></div></Panel><RankingExplanation key={`${selected.story.id}:${businessDate}`} selected={selected} businessDate={businessDate} editorial={editorial} ranking={ranking} onAction={onAction} /></> : <Panel title="Story 证据链"><Empty>从左侧选择一条 Story</Empty></Panel>}</div></div></>
}

function Editions({ editions, selected, onSelect, onAction }: { editions: Json[]; selected: Json | null; onSelect: (id: string) => void; onAction: (operation: string, params?: Json) => void }) {
  return <div className="workbench"><Panel title="Edition 版本" className="list-panel"><div className="rows">{editions.map(edition => <button className={`row selectable ${selected?.edition?.id === edition.id ? "active" : ""}`} key={edition.id} onClick={() => onSelect(edition.id)}><div><strong>{edition.profile_id}</strong><small>{edition.business_date} · {shortId(edition.id)}</small></div><Status value={edition.status} /></button>)}</div></Panel><div className="detail-stack">{selected ? <><Panel title={`${selected.edition.profile_id} · ${selected.edition.business_date}`} aside={<Status value={selected.edition.status} />}><div className="detail-meta"><span>Snapshot <b>{shortId(selected.edition.input_snapshot_id)}</b></span><span>Schema <b>v{selected.edition.schema_version}</b></span><span>Config <b>{shortId(selected.edition.config_hash)}</b></span></div><div className="module-board">{selected.modules.map((module: Json) => <section key={module.module.id}><header><strong>{module.module.title}</strong><span>{module.items.length}</span></header>{module.items.map((item: Json) => <article key={item.id}><b>{item.position + 1}</b><div><strong>{item.title}</strong><small>{item.certainty_label} · priority {item.content_priority.toFixed(1)}</small></div></article>)}</section>)}</div></Panel><Panel title="渲染产物" aside={<button onClick={() => onAction("edition.render", { edition_id: selected.edition.id, format: "html", template: "inter-navy" })}>新增 HTML 渲染</button>}><div className="artifact-grid">{selected.renders?.length ? selected.renders.map((render: Json) => <a key={render.id} href={`${API_BASE}/api/v1/artifacts/${render.id}`} target="_blank" rel="noreferrer"><span>{render.format.toUpperCase()}</span><strong>{render.template_id}</strong><small>{shortId(render.content_hash)}</small></a>) : <Empty />}</div></Panel></> : <Panel title="Edition 详情"><Empty>选择一个版本查看模块和产物</Empty></Panel>}</div></div>
}

function Sources({ data, onAction }: { data: Json | null; onAction: (operation: string, params?: Json) => void }) {
  const health = new Map<string, Json>((data?.health ?? []).map((row: Json) => [row.source_id, row]));
  return <><Panel title="生产信源" aside={<><button onClick={() => onAction("discovery.scan")}>扫描候选</button><button onClick={() => onAction("health.compute")}>生成健康快照</button></>}><div className="source-cards">{data?.sources?.map((source: Json) => { const h = health.get(source.id); return <article key={source.id}><div><Status value={source.enabled ? "enabled" : "disabled"} /><span className="priority">P{100 - source.priority}</span></div><h4>{source.name}</h4><p>{source.id}</p><div className="tags">{source.roles.map((role: string) => <span key={role}>{role}</span>)}</div><footer><span>{source.type} · {source.language ?? "—"}</span><Status value={h?.status ?? "no_snapshot"} /></footer><small className="health-time">最近检测 {h?.created_at ? fmtTime(h.created_at) : "暂无快照"}</small><div className="source-actions"><button onClick={() => onAction("source.test", { source_id: source.id })}>测试</button></div></article> })}</div></Panel><div className="two-col"><Panel title="发现候选"><div className="rows compact">{data?.candidates?.length ? data.candidates.map((candidate: Json) => <div className="row" key={candidate.id}><div><strong>{candidate.name}</strong><small>{candidate.discovery_method} · {shortId(candidate.id)}</small></div><Status value={candidate.status} /></div>) : <Empty />}</div></Panel><Panel title="可靠度快照"><div className="rows compact">{data?.reliability?.length ? data.reliability.slice(0, 10).map((row: Json) => <div className="row" key={row.id}><div><strong>{row.subject_id}</strong><small>{row.topic}/{row.claim_type} · n={row.effective_samples}</small></div><span>{row.estimate == null ? "样本不足" : `${(row.estimate * 100).toFixed(0)}%`}</span></div>) : <Empty>需先积累 Claim Outcome</Empty>}</div></Panel></div></>
}

function Transfers({ data }: { data: Json | null }) {
  const probability = new Map<string, Json>(); (data?.probabilities ?? []).forEach((row: Json) => { if (!probability.has(row.case_id)) probability.set(row.case_id, row) });
  return <Panel title="转会 Case 时间线"><div className="transfer-grid">{data?.cases?.length ? data.cases.map((item: Json) => { const p = probability.get(item.id); return <article key={item.id}><header><Status value={item.status} /><span>{item.direction === "in" ? "INCOMING" : "OUTGOING"}</span></header><h3>{item.player_name}</h3><p>{item.from_club || "?"} <b>→</b> {item.to_club || "?"}</p><div className="probability"><strong>{p ? `${Math.round(p.probability * 100)}%` : "—"}</strong><span>{p ? `${Math.round(p.interval_low * 100)}–${Math.round(p.interval_high * 100)}%` : "暂无概率"}</span></div><footer><span>{item.current_stage}</span><small>{(data.claims ?? []).filter((c: Json) => c.case_id === item.id).length} Claims</small></footer></article> }) : <Empty />}</div></Panel>
}

function Matches({ data, onAction }: { data: Json | null; onAction: (operation: string, params?: Json) => void }) {
  return <div className="two-col"><Panel title="赛程" aside={<button onClick={() => onAction("match.add_fixture")}>录入比赛</button>}><div className="fixture-list">{data?.fixtures?.length ? data.fixtures.map((fixture: Json) => <article key={fixture.id}><div><small>{fixture.competition} · {new Date(fixture.kickoff_at).toLocaleString("zh-CN")}</small><strong>{fixture.home_club} <b>{fixture.home_score ?? "–"} : {fixture.away_score ?? "–"}</b> {fixture.away_club}</strong></div><Status value={fixture.status} /></article>) : <Empty />}</div></Panel><Panel title="国家队征召"><div className="rows compact">{data?.callups?.length ? data.callups.map((callup: Json) => <div className="row" key={callup.id}><div><strong>{callup.player_name}</strong><small>{callup.national_team} · {callup.competition ?? "—"}</small></div><Status value={callup.status} /></div>) : <Empty />}</div></Panel></div>
}

function Quality({ data, onAction }: { data: Json | null; onAction: (operation: string, params?: Json) => void }) {
  const targets = data?.targets ?? {};
  return <><div className="metrics-grid quality-metrics"><Metric label="Recall 目标" value={`${Math.round((targets.recall ?? .9) * 100)}%`} tone="blue" /><Metric label="严重错误" value={targets.serious_errors ?? 0} tone="green" /><Metric label="重复率上限" value={`${Math.round((targets.duplicate_story_rate ?? .05) * 100)}%`} tone="gold" /><Metric label="Job 成功率" value={`${Math.round((targets.job_success_rate ?? .95) * 100)}%`} tone="cyan" /></div><div className="two-col"><Panel title="影子运行趋势" aside={<button onClick={() => onAction("quality.evaluate")}>录入 Gold Set</button>}><div className="chart">{data?.evaluations?.length ? data.evaluations.map((row: Json) => <div key={row.id}><span>{row.report_date}</span><b style={{ height: `${Math.max(5, row.recall * 100)}%` }} title={`${(row.recall * 100).toFixed(0)}%`} /></div>) : <Empty>当前只有少量样本，需完成 7–14 天观察</Empty>}</div></Panel><Panel title="A/B 权重实验" aside={<button onClick={() => onAction("experiment.run")}>新建实验</button>}><div className="rows compact">{data?.experiments?.length ? data.experiments.map((exp: Json) => <div className="row" key={exp.id}><div><strong>{shortId(exp.id)}</strong><small>{exp.business_date} · {Object.keys(exp.override_spec ?? {}).length} 项覆盖</small></div><Status value={exp.status} /></div>) : <Empty />}</div></Panel></div></>
}

function ConfigView({ data }: { data: Json | null }) {
  const sections = data?.effective ? Object.keys(data.effective).filter(key => key !== "schema_version") : [];
  const [active, setActive] = useState("models");
  return <div className="workbench config-view">
    <Panel title="配置域" className="list-panel"><div className="config-nav">
      <button className={active === "models" ? "active" : ""} onClick={() => setActive("models")}>模型 API<span>›</span></button>
      <details className="config-other" open={active !== "models"}>
        <summary>其他配置（只读）</summary>
        <div className="config-nav">
          {sections.map(key => <button className={active === key ? "active" : ""} key={key} onClick={() => setActive(key)}>{key}<span>›</span></button>)}
        </div>
      </details>
    </div></Panel>
    {active === "models"
      ? <Panel title="模型 API"><ModelSettings request={api} /></Panel>
      : <Panel title={`${active}.yaml`} aside={<div className="readonly">只读 · {shortId(data?.hash)}</div>}>
        <JsonBlock value={data?.effective?.[active] ?? {}} />
      </Panel>}
  </div>;
}

function RecoveryHistory({ row }: { row: Json }) {
  const [events, setEvents] = useState<Json[]>([]);
  const [failure, setFailure] = useState("");
  return <details onToggle={event => {
    if (!event.currentTarget.open) return;
    void api<Json>(`/api/v1/operations/${row.id}`).then(value => { setEvents(value.events ?? []); setFailure(""); }).catch(reason => setFailure(String(reason)));
  }}><summary>自动补推 {row.result.recovery.attempts}/{row.result.recovery.delays.length} 次</summary>
    {row.result.recovery.next_at && <small>下次执行 · {fmtTime(row.result.recovery.next_at)}</small>}
    {row.error_message && <small className="bad">{row.error_message}</small>}
    {failure && <small className="bad">{failure}</small>}
    {events.map(event => <small key={event.id}>{fmtTime(event.created_at)} · {event.message}</small>)}
  </details>;
}

function Operations({ operations, meta, runtime, onAction }: { operations: Json[]; meta: Json | null; runtime: Json | null; onAction: (operation: string, params?: Json) => void }) {
  const grouped = useMemo(() => { const result: Record<string, Json[]> = {}; (meta?.operations ?? []).filter((item: Json) => item.kind === "command").forEach((item: Json) => (result[item.group] ??= []).push(item)); return result }, [meta]);
  const queries = (meta?.operations ?? []).filter((item: Json) => item.kind === "query");
  return <><div className="metrics-grid quality-metrics"><Metric label="活动锁" value={runtime?.locks?.length ?? 0} tone="gold" /><Metric label="输入快照" value={runtime?.snapshots?.length ?? 0} tone="blue" /><Metric label="进度状态" value={runtime?.progress?.status ?? "idle"} tone="green" /><Metric label="数据库迁移" value={meta?.database_revision ?? "—"} tone="navy" /></div><Panel title="能力清单" aside={<span className="hint">{meta?.operations?.length ?? 0} 个既有 CLI 能力已映射</span>}><div className="capability-groups">{Object.entries(grouped).map(([group, items]) => <section key={group}><h4>{group}</h4><div>{items.map(item => <button key={item.id} onClick={() => onAction(item.id)}><span>{item.label}</span><small>{item.risk} · {item.permission}</small></button>)}</div></section>)}<section><h4>只读能力</h4><div>{queries.map((item: Json) => <button type="button" key={item.id} disabled><span>{item.label}</span><small>{item.cli_command} · 已由对应视图覆盖</small></button>)}</div></section></div></Panel><Panel title="最近操作"><div className="operation-table"><header><span>操作</span><span>范围</span><span>操作者</span><span>请求时间</span><span>状态</span></header>{operations.map(row => <div key={row.id}><div><strong>{row.operation_id}</strong>{row.result?.recovery && <RecoveryHistory row={row} />}</div><span>{row.club_id ?? "—"} / {row.business_date ?? "—"}</span><span>{row.actor}</span><span>{new Date(row.requested_at).toLocaleString("zh-CN")}</span><Status value={row.status} /></div>)}</div></Panel></>
}

const reviewLabels: Record<string, string> = {
  passed: "审核通过", warnings: "通过，有修改建议",
  blocked: "待修订", failed: "审核失败，可重试",
};
const reviewLocations: Record<string, string> = {
  title: "新闻标题", body: "正文", share_title: "分享标题", digest: "摘要",
};

function DraftReview({ review }: { review: Json }) {
  return <details className="review-details">
    <summary>{reviewLabels[review.status] ?? review.status} · {review.model ?? "模型未配置"}{review.reviewed_at && ` · ${fmtTime(review.reviewed_at)}`}</summary>
    <p>规则版本 {review.prompt_version ?? "—"} · 已检查 {review.checked_count} 项</p>
    {review.model_attempts?.length > 1 && <p>共尝试 {review.model_attempts.length} 次 · 已完成批次使用 {Array.from(new Set<string>(review.batch_models ?? [])).join("、") || "暂无"}</p>}
    {review.verification_method && <p>已依据原文逐项确认并应用修订，审核与修改确认记录均已保留。</p>}
    {review.model_role === "fallback" && <p>主模型未完成，已由备用连接「{review.model_connection === "$default" ? "默认模型" : review.model_connection}」接手，主模型失败记录保留。</p>}
    {review.error && <p className="bad">{review.error}</p>}
    {review.edits?.length > 0 && <section>
      <h4>自动修订建议（{review.edits.length} 处）</h4>
      {review.edits.map((edit: Json, index: number) => <article key={index}>
        <strong>{edit.item_id === "card" ? "分享信息" : `第 ${edit.item_id} 条`} · {reviewLocations[edit.location] ?? "正文"}</strong>
        <p>原句 · {edit.before}</p><p>修改后 · {edit.after}</p><small>{edit.reason}</small>
      </article>)}
    </section>}
    {review.issues?.map((issue: Json, index: number) => <article key={index}>
      <strong>{issue.severity === "block" ? "须修订" : "建议"} · {issue.item_title} · {reviewLocations[issue.location]}</strong>
      <blockquote>{issue.excerpt}</blockquote>
      <p>{issue.explanation}</p><p>建议改法 · {issue.suggestion}</p>
      {issue.repair_rejected && <small>保留原文 · {issue.repair_rejected === "input_budget" ? "单项材料超过修订预算" : "修订与上下文重复"}</small>}
      {issue.evidence_quote && <p>原文依据 · {issue.evidence_quote}</p>}
      {issue.evidence?.length > 0 && <ul>{issue.evidence.map((ref: Json) => <li key={ref.id}>
        {typeof ref.url === "string" && /^https?:\/\//i.test(ref.url)
          ? <a href={ref.url} target="_blank" rel="noreferrer">{ref.title}</a> : ref.title}
      </li>)}</ul>}
    </article>)}
  </details>;
}

function WechatDrafts({ publications, editions, onAction }: { publications: Json[]; editions: Json[]; onAction: (operation: string, params?: Json) => void }) {
  return <div className="workbench">
    <Panel title="公众号草稿推送记录" className="list-panel" aside={<span className="hint">{publications.length} 条</span>}>
      <div className="rows">
        {publications.map(row => <div className="row selectable" key={row.id}>
          <div><strong>{row.business_date} · {shortId(row.edition_id)}</strong><small>{row.external_id ? `草稿 ${row.external_id}` : "尚未推送"} · 尝试 {row.attempt_count}{row.payload?.delivery_verification?.passed && " · 已回读验收"}</small>{row.last_error && <small className="bad">{row.last_error}</small>}
            {row.payload?.needs_review && <small className="bad">待复核，禁止正式发布 · {row.payload.review_reason}</small>}
            {row.payload?.omitted_images?.length > 0 && <details className="review-details"><summary>未能上传 {row.payload.omitted_images.length} 张配图</summary>{row.payload.omitted_images.map((image: Json) => <p key={image.url}>{image.reason} · {image.url}</p>)}</details>}
            {row.payload?.applied_edits?.length > 0 && <details className="review-details"><summary>已自动修订 {row.payload.applied_edits.length} 处</summary>{row.payload.applied_edits.map((edit: Json, index: number) => <article key={index}><strong>第 {edit.round} 轮 · {edit.item_id === "card" ? "分享信息" : `第 ${edit.item_id} 条`} · {reviewLocations[edit.location]}</strong><p>修改前 · {edit.before}</p><p>修改后 · {edit.after}</p><small>{edit.reason}</small></article>)}</details>}</div>
          <div className="action-bar"><Status value={row.display_status ?? row.status} /><button onClick={() => onAction("wechat.preview", { edition_id: row.edition_id })}>预览</button><button onClick={() => onAction("wechat.push", { edition_id: row.edition_id })}>推送</button>{row.external_id && !row.payload?.needs_review && row.status !== "published" && <button className="danger" onClick={() => onAction("wechat.publish", { edition_id: row.edition_id })}>正式群发</button>}{row.external_id && row.status !== "published" && <button className="danger" onClick={() => onAction("wechat.delete", { media_id: row.external_id })}>删除草稿</button>}</div>
        </div>)}
      </div>
      {!publications.length && <Empty>还没有公众号草稿推送记录, 可从下方 Edition 发起</Empty>}
    </Panel>
    <Panel title="从 Edition 推送">
      <div className="rows compact">{editions.map(edition => <div className="review-edition" key={edition.id}>
        <div className="row selectable">
          <div><strong>{edition.profile_id}</strong><small>{edition.business_date} · {shortId(edition.id)}</small></div>
          <div className="action-bar">
            <button onClick={() => onAction("wechat.preview", { edition_id: edition.id })}>预览</button>
            <button onClick={() => onAction("wechat.review", { edition_id: edition.id })}>{edition.wechat_review ? "重新审核" : "运行审核"}</button>
            <button onClick={() => onAction("wechat.push", { edition_id: edition.id })}>推送</button>
          </div>
        </div>
        {edition.wechat_review ? <DraftReview review={edition.wechat_review} /> : <p className="hint">暂无审核结果</p>}
        {edition.wechat_review_history?.length > 0 && <details className="review-details">
          <summary>较早的审核记录（{edition.wechat_review_history.length} 次）</summary>
          {edition.wechat_review_history.map((review: Json) => <DraftReview key={review.artifact_id} review={review} />)}
        </details>}
      </div>)}</div>
      {!editions.length && <Empty>暂无 Edition, 先运行 compose/report</Empty>}
    </Panel>
  </div>;
}

export function OperationDialog({ capability, clubId, businessDate, onClose, onSubmit }: { capability: Json | null; clubId: string; businessDate: string; onClose: () => void; onSubmit: (payload: Json) => void }) {
  const [values, setValues] = useState<Json>(() => ({ ...capability?.initial, _reason: capability?.initial?.reason ?? "" }));
  if (!capability) return null;
  const activeCapability = capability;
  function submit(event: FormEvent) { event.preventDefault(); const parameters: Json = {}; for (const spec of activeCapability.parameters ?? []) { const value = values[spec.name] ?? spec.default; if (value !== undefined && value !== "") parameters[spec.name] = spec.type === "integer" ? Number(value) : spec.type === "number" ? Number(value) : spec.type === "boolean" ? Boolean(value) : spec.type === "list" && typeof value === "string" ? value.split("\n").filter(Boolean) : value; } onSubmit({ operation_id: activeCapability.id, club_id: values.club_id || clubId, business_date: values.business_date || businessDate, parameters, actor: "local-admin", reason: values._reason || `控制台执行 ${activeCapability.label}` }); }
  return <div className="modal-backdrop"><form className="modal" onSubmit={submit}><header><div><p className="eyebrow">CONTROLLED OPERATION</p><h3>{capability.label}</h3><span>{capability.description}</span></div><button type="button" onClick={onClose}>×</button></header><div className={`risk-banner ${capability.risk}`}><strong>{capability.risk.toUpperCase()} 风险</strong><span>{capability.background ? "将在持久化队列中后台执行" : "立即执行"}{capability.network ? " · 包含外部网络访问" : ""}</span></div><div className="form-grid">{(capability.parameters ?? []).filter((spec: Json) => !["club_id", "business_date", "config_dir"].includes(spec.name)).map((spec: Json) => <label key={spec.name}><span>{spec.label}{spec.required && " *"}</span>{spec.type === "boolean" ? <input type="checkbox" checked={Boolean(values[spec.name] ?? spec.default)} onChange={event => setValues({ ...values, [spec.name]: event.target.checked })} /> : spec.choices?.length ? <select required={spec.required} value={values[spec.name] ?? spec.default ?? ""} onChange={event => setValues({ ...values, [spec.name]: event.target.value })}><option value="">请选择</option>{spec.choices.map((choice: string) => <option value={choice} key={choice}>{choice}</option>)}</select> : spec.type === "list" ? <textarea required={spec.required} placeholder={spec.description} value={values[spec.name] ?? ""} onChange={event => setValues({ ...values, [spec.name]: event.target.value })} /> : <input required={spec.required} type={spec.type === "integer" || spec.type === "number" ? "number" : spec.type === "datetime" ? "datetime-local" : spec.type === "date" ? "date" : "text"} min={spec.minimum} max={spec.maximum} value={values[spec.name] ?? spec.default ?? ""} placeholder={spec.description} onChange={event => setValues({ ...values, [spec.name]: event.target.value })} />}</label>)}<label className="full"><span>操作原因</span><input value={values._reason ?? ""} onChange={event => setValues({ ...values, _reason: event.target.value })} placeholder="用于审计记录" /></label></div>{capability.id === "pipeline.run" && <div className="warning-box">完整 run 的 required Source 降级传播仍在既有缺口中, 运行结束后请人工检查 SourceRun。</div>}<footer><button type="button" onClick={onClose}>取消</button><button className="primary" type="submit">确认并加入队列</button></footer></form></div>
}

export default function Home() {
  const [section, setSection] = useState<Section>("overview");
  const [meta, setMeta] = useState<Json | null>(null);
  const [dashboard, setDashboard] = useState<Json | null>(null);
  const [data, setData] = useState<Json>({});
  const [clubId, setClubId] = useState("inter");
  const [businessDate, setBusinessDate] = useState(today);
  const [storyScope, setStoryScope] = useState("publishable");
  const [selectedStoryId, setSelectedStoryId] = useState<string | null>(null);
  const [error, setError] = useState("");
  const [loading, setLoading] = useState(true);
  const [dialog, setDialog] = useState<Json | null>(null);
  const [toast, setToast] = useState("");

  const loadCore = useCallback(async () => { try { setError(""); const nextMeta = await api<Json>("/api/v1/meta"); setMeta(nextMeta); setClubId(current => current || nextMeta.default_club); const nextDashboard = await api<Json>(`/api/v1/dashboard?club_id=${clubId}&business_date=${businessDate}`); setDashboard(nextDashboard); } catch (reason) { setError(reason instanceof Error ? reason.message : String(reason)); } finally { setLoading(false); } }, [clubId, businessDate]);
  useEffect(() => { void loadCore(); }, [loadCore]);

  const loadData = useCallback(async () => { try { if (section === "runs") { const result = await api<Json>(`/api/v1/runs?club_id=${clubId}&page_size=50`); setData((old: Json) => ({ ...old, runs: result.items })); if (result.items[0]) { const detail = await api<Json>(`/api/v1/runs/${result.items[0].id}`); setData((old: Json) => ({ ...old, runDetail: detail })); } } else if (section === "content") { const [result, editions, configuration, detail] = await Promise.all([api<Json>(`/api/v1/stories?club_id=${clubId}&scope=${storyScope}&page_size=50`), api<Json[]>(`/api/v1/editions?club_id=${clubId}&business_date=${businessDate}`), api<Json>("/api/v1/config"), selectedStoryId ? api<Json>(`/api/v1/stories/${selectedStoryId}`) : Promise.resolve(null)]); setData((old: Json) => ({ ...old, stories: result.items, contentEditions: editions, contentConfig: configuration, storyDetail: detail })); } else if (section === "editions") { const rows = await api<Json[]>(`/api/v1/editions?club_id=${clubId}&business_date=${businessDate}`); setData((old: Json) => ({ ...old, editions: rows })); } else if (section === "wechat") { const [publications, editions] = await Promise.all([api<Json[]>(`/api/v1/publications?club_id=${clubId}&business_date=${businessDate}`), api<Json[]>(`/api/v1/editions?club_id=${clubId}&business_date=${businessDate}&include_wechat_review=true`)]); setData((old: Json) => ({ ...old, publications, editions })); } else if (section === "sources") { const value = await api<Json>(`/api/v1/sources?club_id=${clubId}`); setData((old: Json) => ({ ...old, sources: value })); } else if (section === "transfers") { const value = await api<Json>(`/api/v1/transfers?club_id=${clubId}`); setData((old: Json) => ({ ...old, transfers: value })); } else if (section === "matches") { const value = await api<Json>(`/api/v1/matches?club_id=${clubId}`); setData((old: Json) => ({ ...old, matches: value })); } else if (section === "quality") { const value = await api<Json>(`/api/v1/quality?club_id=${clubId}`); setData((old: Json) => ({ ...old, quality: value })); } else if (section === "config") { const value = await api<Json>("/api/v1/config"); setData((old: Json) => ({ ...old, config: value })); } else if (section === "operations") { const [result, runtime] = await Promise.all([api<Json>("/api/v1/operations?page_size=50"), api<Json>(`/api/v1/runtime?club_id=${clubId}&business_date=${businessDate}`)]); setData((old: Json) => ({ ...old, operations: result.items, runtime })); } } catch (reason) { setError(reason instanceof Error ? reason.message : String(reason)); } }, [section, clubId, businessDate, storyScope, selectedStoryId]);
  useEffect(() => { void loadData(); }, [loadData]);
  const refresh = useCallback(async () => { await loadCore(); await loadData(); }, [loadCore, loadData]);

  useEffect(() => {
    const timer = window.setInterval(() => {
      if (document.visibilityState === "visible") void refresh();
    }, 10000);
    return () => window.clearInterval(timer);
  }, [refresh]);

  const openOperation = useCallback((id: string, params?: Json) => { const capability = meta?.operations?.find((item: Json) => item.id === id); if (!capability) return; setDialog({ ...capability, initial: params ?? {} }); }, [meta]);
  async function submitOperation(payload: Json) { try { const idempotency = `${payload.operation_id}:${payload.club_id}:${payload.business_date}:${Date.now()}`; const operation = await api<Json>("/api/v1/operations", { method: "POST", headers: { "Idempotency-Key": idempotency }, body: JSON.stringify(payload) }); setDialog(null); setToast(`已加入操作队列 · ${shortId(operation.id)}`); setTimeout(() => setToast(""), 3500); await loadCore(); await loadData(); } catch (reason) { setError(reason instanceof Error ? reason.message : String(reason)); } }
  async function selectRun(id: string) { const value = await api<Json>(`/api/v1/runs/${id}`); setData((old: Json) => ({ ...old, runDetail: value })); }
  function selectStory(id: string) { setSelectedStoryId(id); }
  useEffect(() => { setSelectedStoryId(null); }, [clubId]);
  async function selectEdition(id: string) { const value = await api<Json>(`/api/v1/editions/${id}`); setData((old: Json) => ({ ...old, editionDetail: value })); }

  return <main className="app-shell">
    <aside className="sidebar"><div className="brand"><div>IN</div><span><strong>INTER NEWS</strong><small>Editorial Intelligence</small></span></div><nav>{sections.map(item => <button className={section === item.id ? "active" : ""} key={item.id} onClick={() => setSection(item.id)} aria-label={item.label}><i>{item.glyph}</i><span>{item.label}</span></button>)}</nav><div className="sidebar-foot"><Status value={error ? "offline" : "connected"} /><small>v{meta?.version ?? "…"} · DB {meta?.database_revision ?? "…"}</small></div></aside>
    <section className="main-area"><header className="topbar"><div><p className="eyebrow">{sections.find(item => item.id === section)?.label}</p><h1>{section === "overview" ? "编辑生产驾驶舱" : sections.find(item => item.id === section)?.label}</h1></div><div className="filters"><label>俱乐部<select value={clubId} onChange={event => setClubId(event.target.value)}>{(meta?.clubs ?? [{ id: "inter", name: { zh: "国际米兰" } }]).map((club: Json) => <option value={club.id} key={club.id}>{club.name.zh}</option>)}</select></label><label>业务日期<input type="date" value={businessDate} onChange={event => setBusinessDate(event.target.value)} /></label><button className="icon-button" onClick={() => void refresh()} aria-label="刷新">↻</button></div></header>{meta?.known_limits?.length && <div className="limit-banner"><strong>运行边界</strong><span>{meta.known_limits[0]}</span><button onClick={() => setSection("config")}>查看全部</button></div>}
      {dashboard?.delivery_recovery?.length > 0 && <section className="warning-box" aria-label="草稿自动恢复状态">
        {dashboard?.delivery_recovery?.map((row: Json) => <div key={row.id} role={row.result?.recovery?.needs_attention ? "alert" : "status"}>
          <strong>{row.business_date} · {shortId(row.parameters?.edition_id)} · {row.result?.recovery?.needs_attention ? "草稿投递需要处理" : row.result?.recovery?.in_progress ? "草稿正在处理，已登记中断恢复" : "草稿等待自动恢复"}</strong>
          <p>{row.result?.recovery?.in_progress ? "正在审稿、上传或回读验收，中断后将自动继续。" : row.result?.recovery?.next_at ? `已补推 ${row.result.recovery.attempts} 次，下一次 ${fmtTime(row.result.recovery.next_at)}` : row.error_message}</p>
          <button onClick={() => setSection("operations")}>查看补推记录</button>
        </div>)}
      </section>}
      <div className="content-area">{loading ? <div className="loading">正在连接本地新闻平台…</div> : error ? <div className="error-state"><strong>控制台无法连接本地 API</strong><p>{error}</p><button onClick={() => void refresh()}>重试</button></div> : section === "overview" ? <Overview dashboard={dashboard} meta={meta} onRun={() => openOperation("pipeline.run")} onNavigate={setSection} /> : section === "runs" ? <Runs runs={data.runs ?? []} selected={data.runDetail ?? null} onSelect={selectRun} meta={meta} /> : section === "content" ? <Content stories={data.stories ?? []} selected={data.storyDetail ?? null} onSelect={selectStory} onAction={openOperation} scope={storyScope} onScopeChange={setStoryScope} businessDate={businessDate} editorial={data.contentConfig?.effective?.editorial} ranking={data.contentConfig?.effective?.ranking} edition={data.contentEditions?.[0]} /> : section === "editions" ? <Editions editions={data.editions ?? []} selected={data.editionDetail ?? null} onSelect={selectEdition} onAction={openOperation} /> : section === "wechat" ? <WechatDrafts publications={data.publications ?? []} editions={data.editions ?? []} onAction={openOperation} /> : section === "sources" ? <Sources data={data.sources ?? null} onAction={openOperation} /> : section === "transfers" ? <Transfers data={data.transfers ?? null} /> : section === "matches" ? <Matches data={data.matches ?? null} onAction={openOperation} /> : section === "quality" ? <Quality data={data.quality ?? null} onAction={openOperation} /> : section === "config" ? <ConfigView data={data.config ?? null} /> : <Operations operations={data.operations ?? []} meta={meta} runtime={data.runtime ?? null} onAction={openOperation} />}</div>
    </section>{dialog && <OperationDialog capability={dialog} clubId={clubId} businessDate={businessDate} onClose={() => setDialog(null)} onSubmit={submitOperation} />}{toast && <div className="toast">✓ {toast}</div>}
  </main>;
}
