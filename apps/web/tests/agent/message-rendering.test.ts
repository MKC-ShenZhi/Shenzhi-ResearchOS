import assert from "node:assert/strict";
import test from "node:test";
import { remarkCitations } from "../../features/agent-chat/components/citation-markers";
import { citationTargets, citedReferenceIds, doiUrl, messageTime, MESSAGE_STATUS, referenceDetails,
  REFERENCE_TYPE, safeReferenceUrl, referenceCardDetails, referenceLink, referenceSummary } from "../../features/agent-chat/components/message-presentation";
import { messageFixture } from "./message-fixtures";

type Node = Parameters<ReturnType<typeof remarkCitations>>[0];

test("image references share first-use numbering with Markdown blocks", () => {
  const ids = citedReferenceIds([
    { id: "first", type: "image", url: "/diagram.png", reference_ids: ["r1", "r2", "r1"] },
    { id: "text", type: "markdown", content: "重复 [[cite:r1]]" },
  ]);
  assert.deepEqual(ids, ["r1", "r2"]);
  assert.deepEqual(citationTargets(messageFixture().references, "image-test", ids).map((item) => item.number), [1, 2]);
});

test("citation numbering follows body order across blocks, independent of source arrival", () => {
  const message = messageFixture();
  const sources = [...message.references].reverse();
  sources.push({ id: "unused", type: "paper", title: "Not cited" });
  const ids = citedReferenceIds(message.blocks);
  assert.deepEqual(ids, ["r2", "r1"]);
  const citations = citationTargets(sources, "test-message", ids);
  assert.deepEqual(citations.map((citation) => citation.id), ["r2", "r1"]);
  const tree: Node = { type: "root", children: [{ type: "paragraph", children: [
    { type: "text", value: "结果 [[cite:r2]]、[[cite:r1]]，再次 [[cite:r2]]。" },
  ] }] };
  remarkCitations({ citations, isStreaming: false })(tree);
  const links = tree.children![0].children!.filter((node) => node.type === "link");
  assert.deepEqual(links.map((node) => node.children![0].value), ["1", "2", "1"]);
  assert.deepEqual(links.map((node) => node.url), ["#test-message-reference-1", "#test-message-reference-2", "#test-message-reference-1"]);
  assert.equal(JSON.stringify(tree).includes("[[cite:"), false);
});

test("pending citations keep numbers when replayed reference events arrive later", () => {
  const message = messageFixture();
  const ids = citedReferenceIds(message.blocks);
  const pending = citationTargets([], "test", ids, true);
  assert.deepEqual(pending.map((item) => [item.number, item.pending]), [[1, true], [2, true]]);
  const partial = citationTargets([message.references[1]], "test", ids, true);
  assert.deepEqual(partial.map((item) => [item.number, item.pending]), [[1, true], [2, false]]);
});

test("literal code, math and existing links do not reserve reference numbers", () => {
  const content = '```text\n[[cite:code]]\n```\n\n`[[cite:inline]]` $[[cite:math]]$\n\n[label [[cite:link]]](https://example.test/)\n\n正文 [[cite:real]]';
  assert.deepEqual(citedReferenceIds([{ id: "b", type: "markdown", content }]), ["real"]);
});

test("citations inside indented list continuations share the message numbering", () => {
  const content = '1. 父级列表\n    - 子项 [[cite:nested]]\n\n正文 [[cite:body]]';
  assert.deepEqual(citedReferenceIds([{ id: "b", type: "markdown", content }]), ["nested", "body"]);
});

test("citations work in tables and emphasis without changing code, math or existing links", () => {
  const citations = citationTargets(messageFixture().references, "test");
  const protectedNodes: Node[] = ["code", "inlineCode", "math", "inlineMath"].map((type) => ({ type, value: "[[cite:r2]]" }));
  protectedNodes.push({ type: "link", url: "https://example.test/", children: [{ type: "text", value: "[[cite:r2]]" }] });
  const tree: Node = { type: "root", children: [
    { type: "table", children: [{ type: "tableRow", children: [{ type: "tableCell", children: [{ type: "text", value: "[[cite:r2]]" }] }] }] },
    { type: "strong", children: [{ type: "text", value: "[[cite:r1]]" }] },
    ...structuredClone(protectedNodes),
  ] };
  remarkCitations({ citations, isStreaming: false })(tree);
  assert.equal(tree.children![0].children![0].children![0].children![0].type, "link");
  assert.equal(tree.children![1].children![0].type, "link");
  assert.deepEqual(tree.children!.slice(2), protectedNodes);
});

test("partial or unresolved citations do not expose source IDs", () => {
  for (const suffix of ["[[", "[[c", "[[ci", "[[cit", "[[cite", "[[cite:", "[[cite:internal_id"]) {
    const tree: Node = { type: "paragraph", children: [{ type: "text", value: `正文${suffix}` }] };
    remarkCitations({ citations: [], isStreaming: true })(tree);
    assert.deepEqual(tree.children, [{ type: "text", value: "正文" }]);
  }
  const tree: Node = { type: "paragraph", children: [{ type: "text", value: "[[cite:internal_id]]" }] };
  remarkCitations({ citations: [], isStreaming: false })(tree);
  assert.deepEqual(tree.children, [{ type: "text", value: "[引用不可用]" }]);
  const repaired: Node = { type: "paragraph", children: [
    { type: "text", value: "正文[" },
    { type: "link", url: "streamdown:incomplete-link", children: [{ type: "text", value: "cite:internal_id" }] },
  ] };
  remarkCitations({ citations: [], isStreaming: true })(repaired);
  assert.deepEqual(repaired.children, [{ type: "text", value: "正文" }]);
});

test("reference presentation selects fields and omits unavailable optional metadata", () => {
  assert.equal(referenceDetails({ id: "internal", type: "paper", title: "Paper", authors: ["Vaswani", "A", "B"], year: 2017, venue: "NeurIPS" }), "Vaswani et al. · NeurIPS 2017");
  assert.equal(referenceDetails({ id: "internal", type: "webpage", title: "Page", url: "https://www.huggingface.co/docs" }), "huggingface.co");
  assert.equal(referenceDetails({ id: "internal", type: "paper", title: "Paper" }), "");
  assert.equal(REFERENCE_TYPE.paper, "论文");
  assert.equal(REFERENCE_TYPE.webpage, "网页");
});

test("paper card references share first-use numbering with Markdown and images", () => {
  const ids = citedReferenceIds([
    { id: "m1", type: "markdown", content: "First [[cite:r1]]" },
    { id: "p", type: "knowledge_entity", entity_type: "paper", entity_id: "paper:opaque", title: "Paper", reference_ids: ["r2", "r1", "r2"] },
    { id: "i", type: "image", url: "/figure.png", reference_ids: ["r2"] },
  ]);
  assert.deepEqual(ids, ["r1", "r2"]);
  assert.deepEqual(citationTargets(messageFixture().references, "test", ids).map((item) => [item.id, item.number]), [["r1", 1], ["r2", 2]]);
});

test("only safe external URLs become navigation targets; DOI links stay on doi.org", () => {
  for (const url of ["javascript:alert(1)", "data:text/html,x", "file:///secret", "//example.test", "https://user:secret@example.test/"]) {
    assert.equal(safeReferenceUrl(url), null);
  }
  assert.equal(safeReferenceUrl("https://example.test/paper"), "https://example.test/paper");
  assert.equal(doiUrl("https://doi.org/10.1/test"), "https://doi.org/10.1%2Ftest");
  assert.equal(doiUrl(null), null);
});

test("Message metadata interprets created_at as seconds and maps all statuses", () => {
  assert.deepEqual(messageTime(1795651200.125), {
    dateTime: "2026-11-26T00:00:00.125Z", label: "2026/11/26 08:00",
  });
  assert.equal(messageTime(Infinity), null);
  assert.deepEqual(Object.keys(MESSAGE_STATUS), ["running", "done", "failed", "stopped", "timeout", "awaiting_input"]);
});

test("source cards select type-specific metadata and direct navigation", () => {
  const paper = { id: "r", type: "paper" as const, title: "Paper", venue: "CoRL", year: 2025,
    authors: ["First", "Second", "Third"], entity_id: "paper:opaque", url: "https://example.org/paper" };
  assert.equal(referenceCardDetails(paper), "CoRL · 2025 · First et al.");
  assert.equal(referenceCardDetails({ id: "w", type: "webpage", title: "Page", authors: ["Do not force into page metadata"] }), "");
  assert.equal(referenceCardDetails({ id: "r", type: "paper", title: "Paper" }), "");
  assert.deepEqual(referenceLink(paper), { href: "/papers/paper%3Aopaque", external: false });
  assert.deepEqual(referenceLink({ ...paper, entity_id: undefined }), { href: "https://example.org/paper", external: true });
  assert.equal(referenceSummary([paper]), "1 篇论文");
  assert.equal(referenceSummary([{ id: "w", type: "webpage", title: "Page" }]), "1 个网页");
  assert.equal(referenceSummary([paper, { id: "w", type: "webpage", title: "Page" }]), "2 个来源");
});
