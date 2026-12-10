import assert from "node:assert/strict";
import test from "node:test";
import { AgentMessageProtocolError, isMarkdownBlock, parseAgentMessage, parseAgentMessageEvent } from "../../clients/backend/agent-message";
import {
  applyMessageEvent, initialMessageState, reconcileMessage, startMessageRun, type AgentMessageState,
} from "../../features/agent-chat/message-state";
import { initialPaperAgentState, paperAgentReducer } from "../../features/knowledge/paper/paper-agent";
import { messageEvents, messageFixture, type MockMessageEvent } from "./message-fixtures";
import { filePresentation } from "../../features/agent-chat/components/blocks/file-presentation";
import { authorPresentation } from "../../features/agent-chat/components/blocks/entities/author-presentation";
import { scholarHref } from "../../lib/navigation/scholar";
import { fundingPresentation } from "../../features/agent-chat/components/blocks/entities/funding-presentation";
import { buildFundingUrl, readFundingUrlState } from "../../features/knowledge/funding/funding-url-state";

function apply(state: AgentMessageState, event: MockMessageEvent): AgentMessageState {
  const parsed = parseAgentMessageEvent({ ...event, data: JSON.stringify(event.data) });
  assert.ok(parsed);
  return applyMessageEvent(state, parsed);
}

test("wire validation preserves code examples without treating them as unresolved references", () => {
  for (const content of ["`[[cite:rX]]`", "```text\n[[cite:rX]]\n```", "    [[cite:rX]]",
    "$[[cite:rX]]$", "\\([[cite:rX]]\\)", "\\[[cite:rX]]"]) {
    const message = messageFixture();
    message.references = [];
    message.blocks = [{ id: "example", type: "markdown", content }];
    assert.equal(parseAgentMessage(message).blocks.filter(isMarkdownBlock)[0].content, content);
  }
});

test("message protocol preserves Markdown, metadata, nulls and omitted fields", () => {
  const message = messageFixture();
  assert.deepEqual(parseAgentMessage(message), message);
  assert.equal(Object.hasOwn(parseAgentMessage(message).references[1], "authors"), false);
  assert.equal(parseAgentMessage(message).references[0].url, null);
  assert.equal(parseAgentMessageEvent({ event: "delta", data: "{}" }), null);
});

test("reference abstracts survive paper/page validation without becoming required", () => {
  const message = messageFixture();
  message.references = message.references.map((reference) => ({ ...reference, abstract: "Original source abstract" }));
  assert.deepEqual(parseAgentMessage(message), message);
  assert.throws(() => parseAgentMessage({ ...message, references: [{ id: "a", type: "author", title: "Author", abstract: "Invalid" }], blocks: [] }), AgentMessageProtocolError);
});

test("file blocks accept only strict fields and authenticated access URLs", () => {
  const message = messageFixture();
  const file = { id: "file", type: "file", filename: "notes.csv", mime_type: "text/csv",
    url: "/api/v2/agent/session/ses_example/file?path=notes.csv&download=true" };
  assert.deepEqual(parseAgentMessage({ ...message, blocks: [file] }).blocks, [file]);
  for (const changes of [
    { filename: " " }, { filename: "../notes.csv" }, { filename: "C:\\notes.csv" },
    { mime_type: "csv" }, { mime_type: "*/*" }, { mime_type: "text/csv; charset=utf-8" },
    { url: "https://example.org/file.csv" }, { url: "file:///srv/notes.csv" },
    { url: "/api/v2/agent/session/s/file?path=%2Fetc%2Fpasswd" },
    { url: "/api/v2/agent/session/s/file?path=../secret" },
    { url: "/api/v2/agent/session/s/file?path=a&path=b" },
    { url: "/api/v2/agent/session/s/file?path=a&owner_id=other" }, { size: 123 },
  ]) assert.throws(() => parseAgentMessage({ ...message, blocks: [{ ...file, ...changes }] }), AgentMessageProtocolError);
});

test("file block whole events assemble and MIME labels do not expose raw types", () => {
  const message = messageFixture();
  const block = { id: "file", type: "file", filename: "notes.pdf", mime_type: "application/pdf",
    url: "/api/v2/agent/session/s/file?path=notes.pdf" };
  let state = apply(initialMessageState(), messageEvents()[0]);
  state = apply(state, { id: "1", event: "block_start", data: { message_id: message.id, block } });
  const bad = apply(state, { id: "2", event: "block_delta", data: { message_id: message.id, block_id: block.id, delta: "bad" } });
  assert.equal(bad.protocolError, "Text delta requires a Markdown block");
  state = apply(state, { id: "3", event: "block_end", data: { message_id: message.id, block_id: block.id } });
  state = apply(state, { id: "4", event: "message_end", data: { message: { ...message, blocks: [block] } } });
  assert.deepEqual(state.message?.blocks, [block]);
  for (const [mime, name] of [
    ["application/pdf", "PDF 文档"], ["text/csv", "CSV 表格"],
    ["application/vnd.openxmlformats-officedocument.spreadsheetml.sheet", "Excel 表格"],
    ["application/vnd.openxmlformats-officedocument.wordprocessingml.document", "Word 文档"],
    ["APPLICATION/PDF", "PDF 文档"], ["application/x-custom", "文件"],
  ]) assert.equal(filePresentation(mime).label, name);
  assert.equal(filePresentation("application/x-custom").icon, "file");
});

test("image blocks validate fields and reference links without entering unknown fallback", () => {
  const message = messageFixture();
  const image = { id: "image", type: "image" as const, url: "/api/v2/agent/assets/session/images/a.png",
    alt: "Architecture", caption: "Figure 1", reference_ids: [message.references[0].id] };
  assert.deepEqual(parseAgentMessage({ ...message, blocks: [image] }).blocks, [image]);
  for (const invalid of [
    { ...image, url: "javascript:alert(1)" }, { ...image, url: "//example.test/a.png" },
    { ...image, url: "https://user:pass@example.test/a.png" }, { ...image, url: "" },
    { ...image, url: "file:///a.png" }, { ...image, alt: 42 }, { ...image, id: " " },
    { ...image, reference_ids: ["missing"] },
  ]) assert.throws(() => parseAgentMessage({ ...message, blocks: [invalid] }), AgentMessageProtocolError);
});

test("image block start/end assemble without text deltas and reject Markdown deltas", () => {
  const message = messageFixture();
  const image = { id: "image", type: "image" as const, url: "https://example.test/diagram.png",
    alt: null, caption: "Figure", reference_ids: [message.references[0].id] };
  let state = apply(initialMessageState(), messageEvents()[0]);
  state = apply(state, { id: "1", event: "reference_upsert", data: { message_id: message.id, reference: message.references[0] } });
  state = apply(state, { id: "2", event: "block_start", data: { message_id: message.id, block: image } });
  assert.deepEqual(state.message?.blocks, [image]);
  const invalid = apply(state, { id: "3", event: "block_delta", data: { message_id: message.id, block_id: image.id, delta: "bad" } });
  assert.equal(invalid.protocolError, "Text delta requires a Markdown block");
  assert.deepEqual(invalid.message?.blocks, [image]);
  state = apply(state, { id: "4", event: "block_end", data: { message_id: message.id, block_id: image.id } });
  state = apply(state, { id: "5", event: "message_end", data: { message: { ...message, blocks: [image] } } });
  assert.deepEqual(state.message?.blocks, [image]);
});

test("paper cards validate strict nested fields, optional data and references", () => {
  const message = messageFixture();
  const card = { id: "paper", type: "knowledge_entity", entity_type: "paper",
    entity_id: "paper:opaque/%2F?x=1", title: "Paper",
    data: { authors: ["A", "B"], year: 2025, venue: "CoRL", abstract: "Summary" }, reference_ids: ["r2"] };
  assert.deepEqual(parseAgentMessage({ ...message, blocks: [card] }).blocks, [card]);
  for (const data of [undefined, null, {}]) {
    const minimal = { ...card, data };
    assert.deepEqual(parseAgentMessage({ ...message, blocks: [minimal] }).blocks, [minimal]);
  }
  for (const updates of [
    { entity_id: " " }, { entity_id: 1 }, { title: "" }, { entity_type: "invented" },
    { data: { authors: [""] } }, { data: { year: "2025" } }, { data: { year: true } },
    { data: { year: 9999 } }, { data: { year: 999 } }, { data: { venue: " " } },
    { data: { url: "https://example.org" } }, { data: { abstract: 42 } },
    { reference_ids: ["missing"] }, { entity_type: "author", data: { authors: ["Paper author"] } },
  ]) assert.throws(() => parseAgentMessage({ ...message, blocks: [{ ...card, ...updates }] }), AgentMessageProtocolError);
});

test("paper cards assemble through ordinary whole-block events", () => {
  const message = messageFixture();
  const card = { id: "paper", type: "knowledge_entity", entity_type: "paper", entity_id: "paper:opaque", title: "Paper" };
  let state = apply(initialMessageState(), messageEvents()[0]);
  state = apply(state, { id: "1", event: "block_start", data: { message_id: message.id, block: card } });
  state = apply(state, { id: "2", event: "block_end", data: { message_id: message.id, block_id: card.id } });
  state = apply(state, { id: "3", event: "message_end", data: { message: { ...message, blocks: [card] } } });
  assert.deepEqual(state.message?.blocks, [card]);
  assert.equal(state.protocolError, null);
});

test("author strict data keeps nulls, zeros and opaque IDs through whole events and snapshots", () => {
  const message = messageFixture();
  const card = { id: "author", type: "knowledge_entity" as const, entity_type: "author" as const,
    entity_id: "scholar:opaque/%2F?x=1", title: "林知远",
    data: { name_zh: "林知远", name_en: "Zhi-Yuan Lin", avatar_path: "/portraits/a.png",
      affiliations: [{ institution: "第一机构", position: null }, { institution: "第二机构" }],
      topics: ["机器学习"], bio_zh: null, bio_en: "Biography",
      metrics: { source_work_count: 0, citation_count: null, h_index: 31 } } };
  const snapshot = { ...message, blocks: [card] };
  assert.deepEqual(parseAgentMessage(snapshot), snapshot);
  for (const data of [undefined, null, {}]) {
    assert.deepEqual(parseAgentMessage({ ...message, blocks: [{ ...card, data }] }).blocks, [{ ...card, data }]);
  }
  let state = apply(initialMessageState(), messageEvents()[0]);
  state = apply(state, { id: "1", event: "reference_upsert", data: { message_id: message.id, reference: message.references[0] } });
  state = apply(state, { id: "2", event: "block_start", data: { message_id: message.id, block: card } });
  const invalid = apply(state, { id: "3", event: "block_delta", data: { message_id: message.id, block_id: card.id, delta: "bad" } });
  assert.equal(invalid.protocolError, "Text delta requires a Markdown block");
  state = apply(state, { id: "4", event: "block_end", data: { message_id: message.id, block_id: card.id } });
  state = apply(state, { id: "5", event: "message_end", data: { message: snapshot } });
  assert.deepEqual(state.message, snapshot);
  assert.deepEqual(reconcileMessage(initialMessageState(), snapshot).message, snapshot);
  assert.equal(scholarHref(card.entity_id), "/knowledge/scholars/scholar%3Aopaque%2F%252F%3Fx%3D1");
});

test("invalid known author fields cannot bypass validation through another entity or unknown block", () => {
  const card = { id: "a", type: "knowledge_entity", entity_type: "author", entity_id: "scholar:opaque", title: "Scholar" };
  const invalidData = [
    { authors: ["Paper"] }, { name_en: 42 }, { affiliations: ["University"] },
    { affiliations: [{ institution: "University", unknown: 1 }] }, { metrics: { paper_count: 1 } },
    { topics: ["A", "B", "C", "D"] }, { topics: [42] },
    ...["source_work_count", "citation_count", "h_index", "i10_index"].flatMap((key) =>
      [-1, 1.5, true, "12"].map((value) => ({ metrics: { [key]: value } }))),
    ...["", "file:///srv/a.png", "C:\\a.png", "javascript:alert(1)", "//example.org/a.png",
      "https://user:pass@example.org/a.png"].map((avatar_path) => ({ avatar_path })),
  ];
  for (const data of invalidData) {
    const invalid = { ...card, data };
    assert.throws(() => parseAgentMessage({ ...messageFixture(), blocks: [invalid] }), AgentMessageProtocolError);
    assert.throws(() => parseAgentMessageEvent({ event: "block_start", data: JSON.stringify({ message_id: "m", block: invalid }) }), AgentMessageProtocolError);
  }
  for (const entity_type of ["paper", "funding", "topic"]) {
    assert.throws(() => parseAgentMessage({ ...messageFixture(), blocks: [{ ...card, entity_type, data: { name_en: "Scholar" } }] }), AgentMessageProtocolError);
  }
  for (const reference_ids of [null, [], ["r2"]]) {
    const block = { ...card, reference_ids };
    assert.throws(() => parseAgentMessage({ ...messageFixture(), blocks: [block] }), AgentMessageProtocolError);
    assert.throws(() => parseAgentMessageEvent({ event: "block_start", data: JSON.stringify({ message_id: "m", block }) }), AgentMessageProtocolError);
  }
});

test("author presentation selects bilingual fields, first affiliation and valid metrics without placeholders", () => {
  const view = authorPresentation("林知远", { name_zh: "林知远", name_en: "Zhi-Yuan Lin",
    affiliations: [{ institution: "第一机构", position: "教授" }, { institution: "第二机构" }],
    topics: ["A", "B", "C"], bio_zh: "中文简介", bio_en: "English biography",
    metrics: { source_work_count: 0, citation_count: null, h_index: 31, i10_index: 8420 } });
  assert.equal(view.secondaryName, "Zhi-Yuan Lin");
  assert.equal(view.affiliation, "第一机构 · 教授");
  assert.equal(view.bio, "中文简介");
  assert.deepEqual(view.topics, ["A", "B", "C"]);
  assert.deepEqual(view.metrics.map(({ label, value }) => [label, value]), [["收录作品", "0"], ["H 指数", "31"], ["i10 指数", "8,420"]]);
  const sparse = authorPresentation("Scholar", { name_en: "Scholar", bio_zh: " ", bio_en: "English", metrics: { citation_count: null } });
  assert.equal(sparse.secondaryName, null);
  assert.equal(sparse.affiliation, "");
  assert.equal(sparse.bio, "English");
  assert.deepEqual(sparse.metrics, []);
  assert.deepEqual(sparse.topics, []);
  assert.equal(authorPresentation("Scholar").bio, null);
  assert.equal(authorPresentation("Scholar", { affiliations: [{}, { institution: "Second" }] }).affiliation, "");
});

test("funding preserves defined fields and missing/null/zero data through events and history", () => {
  const message = messageFixture();
  const card = { id: "f", type: "knowledge_entity", entity_type: "funding",
    entity_id: "funding:opaque/%2F?x=1", title: "基金",
    data: { funding_type: "原始类型", program_category: "研究项目系列",
      navigation_categories: ["研究项目系列", "环境条件项目系列"], paper_count: 128 } };
  const { data: fullData, ...base } = card;
  for (const block of [base, ...[null, {}, fullData, { paper_count: 0 }, { paper_count: null },
    { funding_type: "基金项目" }].map((data) => ({ ...base, data }))]) {
    const snapshot = { ...message, blocks: [block], references: [] };
    assert.deepEqual(parseAgentMessage(snapshot), snapshot);
    let state = apply(initialMessageState(), messageEvents()[0]);
    state = apply(state, { id: "1", event: "block_start", data: { message_id: message.id, block } });
    const invalid = apply(state, { id: "2", event: "block_delta", data: { message_id: message.id, block_id: card.id, delta: "bad" } });
    assert.equal(invalid.protocolError, "Text delta requires a Markdown block");
    state = apply(state, { id: "3", event: "block_end", data: { message_id: message.id, block_id: card.id } });
    state = apply(state, { id: "4", event: "message_end", data: { message: snapshot } });
    assert.deepEqual(state.message, snapshot);
    assert.equal(state.protocolError, null);
    assert.deepEqual(reconcileMessage(initialMessageState(), snapshot).message, snapshot);
  }
  const href = buildFundingUrl(new URLSearchParams(), "", card.entity_id);
  assert.equal(readFundingUrlState(new URL(href, "http://localhost").searchParams).fundingId, card.entity_id);
});

test("funding rejects unknown fields, cross-entity data and invalid counts in snapshots and events", () => {
  const card = { id: "f", type: "knowledge_entity", entity_type: "funding", entity_id: "funding:opaque", title: "基金" };
  for (const changes of [
    ...[-1, 1.5, true, "12"].map((paper_count) => ({ data: { paper_count } })),
    ...[{ amount: 1 }, { principal: "负责人" }, { period: "一年" }, { authors: [] }, { name_en: "Scholar" },
      { funding_type: 1 }, { program_category: [] }, { navigation_categories: "分类" },
      { navigation_categories: [null] }, { navigation_categories: [1] }, { reference_ids: [] }].map((data) => ({ data })),
    ...[null, [], ["r2"]].map((reference_ids) => ({ reference_ids })),
    { references_ids: [] }, { entity_id: " " }, { title: " " },
  ]) {
    const block = { ...card, ...changes };
    assert.throws(() => parseAgentMessage({ ...messageFixture(), blocks: [block] }), AgentMessageProtocolError);
    assert.throws(() => parseAgentMessageEvent({ event: "block_start", data: JSON.stringify({ message_id: "m", block }) }), AgentMessageProtocolError);
  }
  for (const entity_type of ["paper", "author", "topic"]) {
    assert.throws(() => parseAgentMessage({ ...messageFixture(), blocks: [{ ...card, entity_type, data: { paper_count: 0 } }] }), AgentMessageProtocolError);
  }
});

test("funding presentation deduplicates categories and hides absent information without losing zero", () => {
  assert.deepEqual(fundingPresentation({ funding_type: " 上游原始类型 ", program_category: "研究项目系列",
    navigation_categories: ["研究项目系列", "环境条件项目系列", " 环境条件项目系列 ", " "], paper_count: 0 }),
  { fundingType: " 上游原始类型 ", categories: ["研究项目系列", "环境条件项目系列"], paperCount: 0 });
  for (const data of [undefined, null, {}, { funding_type: null, program_category: null, navigation_categories: null, paper_count: null },
    { funding_type: " ", program_category: " ", navigation_categories: [] }]) {
    assert.deepEqual(fundingPresentation(data), { fundingType: null, categories: [], paperCount: null });
  }
  assert.deepEqual(fundingPresentation({ navigation_categories: ["分类"] }).categories, ["分类"]);
});

test("malformed snapshots and duplicate IDs are rejected; unknown blocks stay opaque", () => {
  const message = messageFixture();
  for (const payload of [
    { ...message, schema_version: 2 }, { ...message, created_at: Infinity },
    { ...message, references: [] }, { ...message, blocks: [message.blocks[0], message.blocks[0]] },
    { ...message, references: [...message.references, message.references[0]] },
    { ...message, blocks: [{ id: "broken", type: "markdown", content: 123 }] },
    { ...message, metadata: [] },
  ]) assert.throws(() => parseAgentMessage(payload), AgentMessageProtocolError);
  const unknown = { id: "unsupported", type: "future-type", data: { value: 1 } };
  assert.deepEqual(parseAgentMessage({ ...message, blocks: [unknown] }).blocks, [unknown]);
  assert.throws(() => parseAgentMessage(message, "failed"), AgentMessageProtocolError);
  assert.throws(() => parseAgentMessageEvent({ event: "block_delta", data: '{"delta":1}' }), AgentMessageProtocolError);
  assert.throws(() => parseAgentMessageEvent({ event: "message_end", data: JSON.stringify({ message: { ...message, status: "running" } }) }), AgentMessageProtocolError);
});

test("all blocks and references assemble correctly before the final snapshot arrives", () => {
  const message = messageFixture();
  const events = messageEvents(message);
  let state = startMessageRun(initialMessageState(), "r1");
  for (const event of events.slice(0, -1)) state = apply(state, event);
  assert.deepEqual(state.message?.blocks, message.blocks);
  assert.deepEqual(state.message?.references, message.references);
  assert.equal(state.message?.status, "running");
  assert.equal(state.activeBlockId, null);
  assert.equal(state.ended, false);
  const before = structuredClone(state);
  state = apply(state, events.at(-1)!);
  assert.deepEqual(state.message, message);
  assert.equal(state.ended, true);
  assert.deepEqual(before.message?.blocks, message.blocks);
});

test("replayed event IDs do not duplicate blocks, deltas or references", () => {
  const events = messageEvents();
  let state = startMessageRun(initialMessageState(), "r1");
  for (const event of events.slice(0, 7)) {
    state = apply(state, event);
    const once = state;
    state = apply(state, event);
    assert.equal(state, once);
  }
  // Reconnect from zero with the current partial state; duplicate run_start is harmless.
  assert.equal(startMessageRun(state, "r1"), state);
  for (const event of events) state = apply(state, event);
  assert.deepEqual(state.message, messageFixture());
  const complete = state;
  for (const event of events) state = apply(state, event);
  assert.equal(state, complete);
});

test("upsert replaces a reference in place and a new Run cannot inherit prior blocks", () => {
  let state = messageEvents().slice(0, 3).reduce(apply, startMessageRun(initialMessageState(), "r1"));
  state = apply(state, { id: "3", event: "reference_upsert", data: {
    message_id: "msg_mock", reference: { ...messageFixture().references[0], title: "补全标题", authors: ["新作者"] },
  } });
  assert.deepEqual(state.message?.references.map((reference) => reference.id), ["r2", "r1"]);
  assert.equal(state.message?.references[0].title, "补全标题");
  state = startMessageRun(state, "r2");
  assert.equal(state.message, null);
  assert.equal(state.lastEventId, null);
  state = messageEvents(messageFixture("failed", "msg_retry")).reduce(apply, state);
  assert.deepEqual(state.message, messageFixture("failed", "msg_retry"));
});

test("bad associations or order retain valid content and final snapshots repair state", () => {
  let state = messageEvents().slice(0, 5).reduce(apply, initialMessageState());
  const partial = structuredClone(state.message);
  const stale = apply(state, { id: "10", event: "block_delta", data: { message_id: "old_message", block_id: "b2", delta: "wrong" } });
  assert.equal(stale, state);
  state = apply(state, { id: "10", event: "block_delta", data: { message_id: "msg_mock", block_id: "missing", delta: "wrong" } });
  assert.deepEqual(state.message, partial);
  assert.ok(state.protocolError);
  state = apply(state, { id: "11", event: "block_start", data: { message_id: "msg_mock", block: { id: "overlap", type: "markdown", content: "wrong" } } });
  assert.deepEqual(state.message, partial);
  state = apply(state, { ...messageEvents().at(-1)!, id: "12" });
  assert.deepEqual(state.message, messageFixture());
  assert.equal(state.protocolError, null);
  assert.equal(apply(state, { id: "13", event: "block_delta", data: { message_id: "msg_mock", block_id: "b1", delta: "late" } }), state);
});

test("reference arrival can follow deltas and citation markers can span deltas", () => {
  const message = messageFixture();
  let state = apply(initialMessageState(), messageEvents()[0]);
  state = apply(state, { id: "1", event: "block_start", data: { message_id: message.id, block: { id: "b", type: "markdown", content: "" } } });
  for (const [index, delta] of ["结果 [[ci", "te:r2", "]]"].entries()) {
    state = apply(state, { id: String(index + 2), event: "block_delta", data: { message_id: message.id, block_id: "b", delta } });
  }
  state = apply(state, { id: "5", event: "reference_upsert", data: { message_id: message.id, reference: message.references[0] } });
  assert.equal(state.message?.blocks.filter(isMarkdownBlock)[0].content, "结果 [[cite:r2]]");
  assert.equal(state.message?.references[0].id, "r2");
});

test("terminal snapshots replace partial state instead of appending; legacy results retain it", () => {
  let state = messageEvents().slice(0, 5).reduce(apply, initialMessageState());
  assert.equal(reconcileMessage(state, null), state);
  assert.equal(reconcileMessage(state, undefined), state);
  for (const status of ["done", "failed", "stopped", "timeout", "awaiting_input"] as const) {
    const final = messageFixture(status);
    const once = reconcileMessage(state, final);
    assert.deepEqual(once.message, final);
    assert.deepEqual(reconcileMessage(once, final).message, final);
    final.blocks[0].content = "consumer mutation";
    assert.deepEqual(once.message, messageFixture(status));
  }
  const message = messageFixture();
  state = reconcileMessage(state, message);
  message.references[0].authors?.reverse();
  assert.deepEqual(state.message, messageFixture());
});

test("Paper Agent reuses Block assembly without changing its legacy content or rendered state", () => {
  let state = paperAgentReducer(initialPaperAgentState("p1"), { type: "start", question: "q", userId: "u1", assistantId: "a1" });
  state = paperAgentReducer(state, { type: "run_start", assistantId: "a1", runId: "r1" });
  for (const event of messageEvents().slice(0, -1)) {
    const parsed = parseAgentMessageEvent({ ...event, data: JSON.stringify(event.data) })!;
    state = paperAgentReducer(state, { type: "message_event", assistantId: "a1", event: parsed });
  }
  assert.deepEqual(state.turns[1].structured?.message?.blocks, messageFixture().blocks);
  assert.equal(state.turns[1].content, "");
  state = paperAgentReducer(state, { type: "result", assistantId: "a1", result: {
    status: "done", final_text: "旧正文", message: messageFixture(), turns: 1, duration_ms: 9,
  } });
  assert.equal(state.turns[1].content, "旧正文");
  assert.deepEqual(state.turns[1].structured?.message, messageFixture());
});
