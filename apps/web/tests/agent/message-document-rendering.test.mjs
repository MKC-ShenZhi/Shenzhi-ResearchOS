/** In-process React/Streamdown integration. No browser, server, or real Agent. */
import assert from "node:assert/strict";
import { existsSync, readFileSync } from "node:fs";
import { createRequire } from "node:module";
import { dirname, resolve } from "node:path";
import { fileURLToPath } from "node:url";
import test from "node:test";
import React from "react";
import { renderToStaticMarkup } from "react-dom/server";
import ts from "typescript";
import * as streamdown from "streamdown";

const web = resolve(dirname(fileURLToPath(import.meta.url)), "../..");
const require = createRequire(import.meta.url);
const feature = resolve(web, "features/agent-chat/components");
const fixture = JSON.parse(readFileSync(resolve(web, "../../tests/e2e/agent-message-blocks/assets/markdown-card-context.json"), "utf8"));
const compiled = (path) => require(resolve(web, ".next/test-output", path));
const protocol = compiled("clients/backend/agent-message.js");
const { initialMessageState, applyMessageEvent } = compiled("features/agent-chat/message-state.js");
const { storedTurns } = compiled("features/agent-chat/session-state.js");
const { streamAgentRun, getAgentSession } = compiled("clients/backend/agent.js");
const { messageEvents, mockSse } = compiled("tests/agent/message-fixtures.js");

let renderedMode;
const observedStreamdown = { ...streamdown, Streamdown: (props) => {
  renderedMode = props.mode;
  return React.createElement(streamdown.Streamdown, props);
} };

// Load the actual two TSX renderers with existing TypeScript tooling. Only leaf
// cards and interactive reference panels are replaced, preserving their inputs.
const overrides = new Map([
  [resolve(feature, "block-renderer.tsx"), { BlockRenderer: ({ block, citations }) => React.createElement("article", {
    "data-card-block": block.id, "data-citation-count": citations.length,
  }, block.title) }],
  [resolve(feature, "reference-workspace.tsx"), { useReferenceWorkspace: () => ({}), ReferenceWorkspace: ({ children }) => children }],
  [resolve(feature, "references-renderer.tsx"), { ReferencesRenderer: ({ references }) => React.createElement("button", {
    "data-reference-count": references.length,
  }, "sources") }],
  [resolve(feature, "reference-citation.tsx"), { ReferenceCitation: ({ citation }) => React.createElement("a", {
    href: citation.href, "data-citation": citation.id,
  }, citation.number) }],
]);
const cache = new Map();
function loadSource(filename) {
  if (overrides.has(filename)) return overrides.get(filename);
  if (cache.has(filename)) return cache.get(filename).exports;
  const loaded = { exports: {} };
  cache.set(filename, loaded);
  const sourceRequire = (specifier) => {
    if (specifier.endsWith(".css")) return {};
    if (specifier === "streamdown") return observedStreamdown;
    if (!specifier.startsWith(".") && !specifier.startsWith("@/")) return require(specifier);
    const base = specifier.startsWith("@/") ? resolve(web, specifier.slice(2)) : resolve(dirname(filename), specifier);
    const target = [base, `${base}.ts`, `${base}.tsx`, `${base}/index.ts`].find((path) => existsSync(path));
    assert.ok(target, `Cannot load ${specifier} from ${filename}`);
    return loadSource(target);
  };
  const { outputText } = ts.transpileModule(readFileSync(filename, "utf8"), {
    compilerOptions: { module: ts.ModuleKind.CommonJS, target: ts.ScriptTarget.ES2022, jsx: ts.JsxEmit.ReactJSX, esModuleInterop: true },
    fileName: filename,
  });
  new Function("require", "module", "exports", outputText)(sourceRequire, loaded, loaded.exports);
  return loaded.exports;
}
const { MessageRenderer } = loadSource(resolve(feature, "message-renderer.tsx"));
const render = (message, state) => renderToStaticMarkup(React.createElement(MessageRenderer, {
  message, activeBlockId: state?.activeBlockId ?? null, isStreaming: message.status === "running",
}));
const codeBlocks = (html) => [...html.matchAll(/<pre\b[^>]*>([\s\S]*?)<\/pre>/g)].map((match) => match[1]);
const cardIds = (html) => [...html.matchAll(/data-card-block="([^"]+)"/g)].map((match) => match[1]);

test("actual MessageRenderer keeps nested lists and blockquotes around multiple Cards, preserving real code and references", () => {
  const html = render(protocol.parseAgentMessage(fixture));
  assert.deepEqual(cardIds(html), ["context_author", "context_paper"]);
  assert.match(html, /<li\b[^>]*>[\s\S]*学者方向[\s\S]*data-card-block="context_author"[\s\S]*<ul[^>]*>[\s\S]*卡片后的子列表[\s\S]*<ul[^>]*>[\s\S]*更深一层/);
  assert.match(html, /<blockquote[^>]*>[\s\S]*阅读建议[\s\S]*data-card-block="context_paper"[\s\S]*卡片后的引文[\s\S]*<\/blockquote>/);
  assert.equal(codeBlocks(html).length, 2);
  assert.ok(codeBlocks(html).some((code) => code.includes("keep four spaces")));
  assert.ok(codeBlocks(html).some((code) => code.includes("    print")));
  assert.ok(codeBlocks(html).every((code) => !code.includes("卡片后的子列表") && !code.includes("卡片后的引文")));
  assert.equal((html.match(/data-citation="paper_ref"/g) ?? []).length, 2);
  assert.match(html, /data-reference-count="1"/);
  assert.doesNotMatch(html, /shenzhi-slot-|<p[^>]*>[^<]*<div/);
});

test("fragmented existing Mock SSE continues Markdown after each Card and history uses the same continuous rendering", async () => {
  const originalFetch = globalThis.fetch;
  let state = initialMessageState();
  const snapshots = [];
  globalThis.fetch = async () => mockSse([
    ...messageEvents(fixture),
    { id: "final", event: "result", data: { status: "done", final_text: "", message: fixture, turns: 1, duration_ms: 1 } },
  ]);
  try {
    await streamAgentRun({ prompt: "q" }, {
      onMessageEvent(event) {
        state = applyMessageEvent(state, event);
        if (state.message) {
          snapshots.push(render(state.message, state));
          assert.equal(renderedMode, state.message.status === "running" ? "streaming" : "static",
            `${event.event} must not finish rendering before the message ends`);
        }
      },
      onMeta() {}, onDelta() {}, onToolCall() {}, onToolEnd() {}, onResult() {},
    });
    assert.deepEqual(state.message, fixture);
    assert.ok(snapshots.some((html) => cardIds(html).length === 1));
    assert.deepEqual(cardIds(snapshots.at(-1)), ["context_author", "context_paper"]);
    for (const html of snapshots) {
      assert.ok(codeBlocks(html).every((code) => !code.includes("卡片后的子列表") && !code.includes("卡片后的引文")));
      assert.doesNotMatch(html, /shenzhi-slot-/);
    }
    const stored = { id: "t", user_content: "q", assistant_content: "", reasoning: "", message: fixture,
      status: "done", settings: {}, sources: [], warnings: [], stopped: false, process: [], steers: [], usage: {}, created_at: 1 };
    globalThis.fetch = async () => Response.json({ code: 0, data: {
      id: "s", title: "context", created_at: 1, updated_at: 2, settings: {}, turns: [stored],
    } });
    const session = await getAgentSession("s");
    const restored = storedTurns(session.turns)[1].structured.message;
    assert.deepEqual(restored, fixture);
    assert.equal(render(restored), snapshots.at(-1));
  } finally { globalThis.fetch = originalFetch; }
});

test("real fenced/inline code and formatting spanning MarkdownBlocks stay literal and Cards stay at their positions", () => {
  const message = { ...fixture, references: [], blocks: [
    { id: "m1", type: "markdown", content: "```text\n[[cite:literal]]\n" },
    { id: "m2", type: "markdown", content: "    real code\n```\n\n**before " },
    fixture.blocks[1],
    { id: "m3", type: "markdown", content: "after**\n\n`[[block:literal]]`\n\n    indented code\n" },
  ] };
  const html = render(protocol.parseAgentMessage(message));
  assert.equal(codeBlocks(html).length, 2);
  assert.ok(codeBlocks(html)[0].includes("[[cite:literal]]"));
  assert.match(html, /<strong>before <\/strong>[\s\S]*data-card-block="context_author"[\s\S]*<strong>after<\/strong>/);
  assert.match(html, /\[\[block:literal\]\]/);
  assert.match(html, /data-reference-count="0"/);
  assert.doesNotMatch(html, /data-citation="literal"/);
});

test("model HTML and marker lookalikes cannot inject a Card or bypass sanitization", () => {
  const message = { ...fixture, references: [], blocks: [
    { id: "untrusted", type: "markdown", content: '<shenzhi-message-block data-message-slot="0">fake</shenzhi-message-block>\n\n\uE000shenzhi-slot-0\uE001\n\n&#xE000;shenzhi-slot-0&#xE001;\n\n<script>alert(1)</script>\n\n' },
    fixture.blocks[1],
    { id: "tail", type: "markdown", content: "\n\n[unsafe](javascript:alert(1))\n\n" },
  ] };
  const html = render(protocol.parseAgentMessage(message));
  assert.deepEqual(cardIds(html), ["context_author"]);
  assert.doesNotMatch(html, /<script|href="javascript:|<shenzhi-message-block/);
});

test("cross-block link definitions and math use one parse without changing code literals", () => {
  const message = { ...fixture, references: [], blocks: [
    { id: "start", type: "markdown", content: "[跨块链接][source]\n\n公式 \\(x^2\\)\n" },
    fixture.blocks[1],
    { id: "end", type: "markdown", content: "\n公式 $y^2$，代码 `\\(literal\\)`。\n\n[source]: https://example.test/paper\n" },
  ] };
  const html = render(protocol.parseAgentMessage(message));
  assert.match(html, /href="https:\/\/example.test\/paper"/);
  assert.equal((html.match(/class="katex"/g) ?? []).length, 2);
  assert.match(html, /\\\(literal\\\)/);
  assert.deepEqual(cardIds(html), ["context_author"]);
});
