import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { resolve } from "node:path";
import test from "node:test";
import { isMarkdownBlock, parseAgentMessage, type AgentMessage } from "../../clients/backend/agent-message";
import { messageDocument, continuousMessageMarkdown } from "../../features/agent-chat/components/message-document";
import { citedReferenceIds } from "../../features/agent-chat/components/message-presentation";

const fixture = parseAgentMessage(JSON.parse(readFileSync(resolve(process.cwd(), "../../tests/e2e/agent-message-blocks/assets/markdown-card-context.json"), "utf8")));

test("one message document keeps exact Markdown whitespace and ordered non-Markdown slots", () => {
  const document = messageDocument(fixture.blocks);
  const raw = fixture.blocks.filter(isMarkdownBlock).map((block) => block.content).join("");
  assert.equal(document.markdown, raw);
  assert.equal(document.slots.length, 2);
  assert.deepEqual(document.slots.map((slot) => slot.block.id), ["context_author", "context_paper"]);
  let restored = document.content;
  for (const { token } of document.slots) restored = restored.replace(token, "");
  assert.equal(restored, raw);
  assert.ok(document.content.indexOf(document.slots[0].token) < document.content.indexOf("卡片后的子列表"));
  assert.ok(document.content.indexOf(document.slots[1].token) < document.content.indexOf("卡片后的引文"));
  assert.deepEqual(continuousMessageMarkdown(document.content), [document.content]);
  assert.match(document.markdown, /\n    - 卡片后的子列表/);
  assert.match(document.markdown, /\n    print\('keep four spaces'\)/);
});

test("model-authored slot lookalikes cannot claim a controlled block, including split lookalikes", () => {
  const blocks: AgentMessage["blocks"] = [
    { id: "a", type: "markdown", content: "\uE000shenzhi-" },
    { id: "b", type: "markdown", content: "slot-0\uE001" },
    fixture.blocks[1],
  ];
  const document = messageDocument(blocks);
  assert.notEqual(document.slots[0].token, document.markdown);
  assert.ok(!document.markdown.includes(document.slots[0].token));
  assert.equal(messageDocument([]).content, "");
  assert.equal(messageDocument([fixture.blocks[1]]).slots.length, 1);
});

test("reference numbering shares continuous code/list context and interleaves Card references", () => {
  assert.deepEqual(citedReferenceIds(fixture.blocks), ["paper_ref"]);
  const blocks: AgentMessage["blocks"] = [
    { id: "before", type: "markdown", content: "- 父列表 [[cite:r1]]\n" },
    { id: "paper", type: "knowledge_entity", entity_type: "paper", entity_id: "p", title: "Paper", reference_ids: ["r2"] },
    { id: "after", type: "markdown", content: "\n    - 子列表 [[cite:r3]]\n\n```text\n[[cite:literal1]]\n" },
    { id: "code_continuation", type: "markdown", content: "[[cite:literal2]]\n```\n\n结尾 [[cite:r1]]" },
  ];
  assert.deepEqual(citedReferenceIds(blocks), ["r1", "r2", "r3"]);
  assert.deepEqual(citedReferenceIds([
    { id: "link", type: "markdown", content: "[source](https://example.test/) [[cite:r1]]\n" },
    blocks[1],
    { id: "next", type: "markdown", content: "[literal [[cite:example]]](https://example.test/) [[cite:r3]]" },
  ]), ["r1", "r2", "r3"]);
  assert.deepEqual(citedReferenceIds([
    { id: "image", type: "image", url: "/image.png", reference_ids: ["r1"] },
    blocks[1],
    { id: "same-offset", type: "markdown", content: "[[cite:r3]]" },
  ]), ["r1", "r2", "r3"]);
});
