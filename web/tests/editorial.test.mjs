import assert from "node:assert/strict";
import test from "node:test";
import { createElement } from "react";
import { renderToStaticMarkup } from "react-dom/server";
import { createServer } from "vite";

test("ranking explanation displays the selected date and actual contributions", async () => {
  const server = await createServer({ server: { middlewareMode: true }, appType: "custom", optimizeDeps: { noDiscovery: true, include: [] } });
  try {
    const { RankingExplanation, EditorialWorkflow } = await server.ssrLoadModule("/app/editorial.tsx");
    const onAction = () => {};
    const markup = renderToStaticMarkup(createElement(RankingExplanation, {
      businessDate: "2026-10-10", onAction,
      editorial: { modules: [{ id: "transfer_radar", label: "转会雷达" }, { id: "player_life", label: "球员生活" }] },
      ranking: { strong_rules: [{ id: "official_transfer_p0", description: "官方转会优先" }] },
      selected: {
        story: { id: "story-1" },
        ranks: [
          { business_date: "2026-10-09", tier: "P4", module_id: "old-module", content_priority: 999 },
          { business_date: "2026-10-10", tier: "P0", module_id: "transfer_radar", content_priority: 11,
            rules_version: "r1", strong_rule_hits: ["official_transfer_p0"],
            breakdown: { factors: { base_importance: 0.5 }, weights: { base_importance: 0.22 } } },
        ],
        reviews: [
          { id: "old", business_date: "2026-10-09", action: "hide", reason: "昨天的原因" },
          { id: "today", business_date: "2026-10-10", action: "demote", operator: "编辑甲", reason: "缺少新进展", created_at: "2026-10-10T00:00:00Z" },
        ],
      },
    }));
    assert.match(markup, /新闻重要性/);
    assert.match(markup, /22%/);
    assert.match(markup, /11\.0/);
    assert.match(markup, /官方转会优先/);
    assert.match(markup, /恢复自动/);
    assert.match(markup, /球员生活/);
    assert.match(markup, /缺少新进展/);
    assert.doesNotMatch(markup, /999|old-module|昨天的原因/);

    const empty = renderToStaticMarkup(createElement(RankingExplanation, {
      businessDate: "2026-10-11", selected: { story: { id: "story-1" } }, onAction,
    }));
    assert.match(empty, /该日期没有这条新闻的排序记录/);
    assert.match(empty, /恢复自动/);
    const workflow = renderToStaticMarkup(createElement(EditorialWorkflow, { onAction }));
    assert.match(workflow, /disabled=""/);
    assert.match(workflow, /已有草稿不会自动更新/);
    const { OperationDialog } = await server.ssrLoadModule("/app/page.tsx");
    const dialog = renderToStaticMarkup(createElement(OperationDialog, {
      clubId: "inter", businessDate: "2026-10-10", onClose: () => {}, onSubmit: () => {},
      capability: { id: "editorial.review", label: "人工编辑动作", risk: "medium",
        initial: { story: "story-1", action: "reset", reason: "重新使用自动排序" },
        parameters: [{ name: "story", label: "Story ID", required: true, type: "string" },
          { name: "action", label: "动作", required: true, choices: ["pin", "reset"] }] },
    }));
    assert.match(dialog, /value="story-1"/);
    assert.match(dialog, /value="reset" selected=""/);
    assert.match(dialog, /value="重新使用自动排序"/);
  } finally {
    await server.close();
  }
});
