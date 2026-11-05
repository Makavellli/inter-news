import { useState } from "react";

type Json = Record<string, any>;
type Action = (operation: string, params?: Json) => void;

const factorLabels: Record<string, string> = {
  base_importance: "新闻重要性", context_match: "当日情境匹配", urgency: "时效紧迫度",
  freshness: "新鲜度", delta_novelty: "事件新进展", team_scope: "球队范围",
  fan_interest: "球迷关注度", diversity_adjustment: "内容多样性",
};
const actionLabels: Record<string, string> = {
  pin: "置顶层级", boost: "提升", demote: "降权", hide: "隐藏",
  change_module: "换栏目", reset: "恢复自动",
};
const number = (value: unknown) => typeof value === "number" && Number.isFinite(value) ? value : 0;

export function EditorialWorkflow({ edition, onAction }: { edition?: Json; onAction: Action }) {
  return <section className="notice editorial-workflow">
    <div><strong>人工编辑流程</strong><p>选新闻并记录调整 → 重算当日排序 → 生成新版本 → 到公众号草稿页预览与推送。队列执行完成后刷新查看结果。</p>
      <small>自动情境会影响排序，权重不会自行学习修改。置顶是调整优先层级，头条仍受可信度、比赛日和栏目规则约束。</small></div>
    <div className="action-bar"><button onClick={() => onAction("pipeline.rank")}>重算当日排序</button>
      <button disabled={!edition} title={edition ? "沿用当前 Edition 的输入快照，生成独立版本" : "当前日期尚无 Edition，请先运行生产流程"}
        onClick={() => onAction("edition.compose", { profile: edition?.profile_id, profile_version: `review-${Date.now()}`, input_snapshot_id: edition?.input_snapshot_id })}>生成调整版 Edition</button></div>
    <small>新版本沿用原稿输入快照，已有草稿不会自动更新。栏目内阅读顺序还会依据发布时间或比赛叙事阶段调整。</small>
  </section>;
}

export function RankingExplanation({ selected, businessDate, editorial, ranking, onAction }: {
  selected: Json; businessDate: string; editorial?: Json; ranking?: Json; onAction: Action;
}) {
  const rank = (selected.ranks ?? []).find((row: Json) => row.business_date === businessDate);
  const modules: Json[] = editorial?.modules ?? [];
  const defaultModule = rank?.module_id ?? editorial?.category_to_module?.[selected.classification?.category] ?? "";
  const [moduleId, setModuleId] = useState(defaultModule);
  const reviews = (selected.reviews ?? []).filter((row: Json) => row.business_date === businessDate);
  const action = (name: string, extras: Json = {}) => onAction("editorial.review", {
    story: selected.story.id, action: name, reason: `内容工作台：${actionLabels[name] ?? name}`, ...extras,
  });
  const ruleLabels = new Map<string, string>((ranking?.strong_rules ?? []).map((rule: Json) => [rule.id, rule.description || rule.id]));
  const factors = Object.entries(rank?.breakdown?.factors ?? {});

  return <section className="panel editorial-explanation">
    <header className="panel-header"><h3>当日排序与人工调整 · {businessDate}</h3><span className="hint">规则 {rank?.rules_version ?? "尚未计算"}</span></header>
    <p>可信度决定事实表达边界；编辑优先级决定选稿倾向。人工动作仅针对所选业务日期，不改写事实和来源。</p>
    {rank ? <>
      <div className="decision-grid"><div><span>优先层级</span><strong>{rank.tier}</strong></div><div><span>编辑优先级</span><strong>{number(rank.content_priority).toFixed(1)}</strong></div><div><span>所属栏目</span><strong>{modules.find(module => module.id === rank.module_id)?.label ?? rank.module_id}</strong></div></div>
      <div className="editorial-factor-scroll"><table className="editorial-factors"><thead><tr><th>因素</th><th>取值</th><th>权重</th><th>贡献分</th></tr></thead><tbody>{factors.map(([name, value]) => {
        const weight = number(rank.breakdown?.weights?.[name]);
        return <tr key={name}><th>{factorLabels[name] ?? name}</th><td>{number(value).toFixed(2)}</td><td>{(weight * 100).toFixed(0)}%</td><td>{(number(value) * weight * 100).toFixed(1)}</td></tr>;
      })}</tbody></table></div>
      <p><strong>命中强规则：</strong>{rank.strong_rule_hits?.length ? rank.strong_rule_hits.map((id: string) => ruleLabels.get(id) ?? id).join("；") : "无，使用基础发布层级"}</p>
      <small>以上是排序计算记录，不是最终稿件的阅读序号；已生成 Edition 的内容与顺序以其预览为准。</small>
    </> : <p className="notice">该日期没有这条新闻的排序记录，可能尚未计算、已隐藏或未入选。可先查看人工记录，再重算当日排序。</p>}
    <div className="action-bar editorial-actions">
      <button onClick={() => action("pin")}>置顶层级</button><button onClick={() => action("boost")}>提升</button>
      <button onClick={() => action("demote")}>降权</button><button className="danger" onClick={() => action("hide")}>隐藏</button>
      <button onClick={() => action("reset")}>恢复自动</button>
      <label>目标栏目<select aria-label="目标栏目" value={moduleId} onChange={event => setModuleId(event.target.value)}><option value="">请选择</option>{modules.map(module => <option key={module.id} value={module.id}>{module.label}</option>)}</select></label>
      <button disabled={!moduleId} onClick={() => action("change-module", { module: moduleId })}>换栏目</button>
    </div>
    <p className="hint">层级和栏目分别取最新有效调整；隐藏按有效期生效，可用“恢复自动”解除。恢复后较早的人工动作保留审计，退出当日排序计算。所有动作需重算后生效。</p>
    <details><summary>当日人工操作记录（{reviews.length}）</summary>{reviews.length ? <ul>{reviews.map((row: Json) => <li key={row.id}>{actionLabels[row.action] ?? row.action}{row.module_id ? ` → ${modules.find(module => module.id === row.module_id)?.label ?? row.module_id}` : ""} · {row.operator} · {row.reason || "未填写原因"} · {new Date(row.created_at).toLocaleString("zh-CN")}{row.expires_at ? ` · 到期 ${new Date(row.expires_at).toLocaleString("zh-CN")}` : ""}</li>)}</ul> : <p>尚无人工调整。</p>}</details>
  </section>;
}
