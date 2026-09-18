import assert from "node:assert/strict";
import { readFile } from "node:fs/promises";
import test from "node:test";

const root = new URL("../", import.meta.url);

test("build contains the product console and no starter preview", async () => {
  const [page, index, css, packageJson, builtIndex] = await Promise.all([
    readFile(new URL("app/page.tsx", root), "utf8"),
    readFile(new URL("index.html", root), "utf8"),
    readFile(new URL("app/globals.css", root), "utf8"),
    readFile(new URL("package.json", root), "utf8"),
    readFile(new URL("dist/index.html", root), "utf8"),
  ]);

  assert.match(page, /编辑生产驾驶舱/);
  assert.match(page, /14 节点生产链/);
  assert.match(page, /内容工作台/);
  assert.match(page, /Edition 与产物/);
  assert.match(page, /配置中心/);
  assert.match(index, /Inter News · 编辑生产控制台/);
  assert.match(builtIndex, /<div id="root"><\/div>/);
  assert.match(css, /--navy:#06142d/);
  assert.doesNotMatch(page, /SkeletonPreview|codex-preview/);
  assert.doesNotMatch(packageJson, /react-loading-skeleton/);
  assert.doesNotMatch(packageJson, /vinext|wrangler|cloudflare/);
});
