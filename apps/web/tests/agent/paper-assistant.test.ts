import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import test from "node:test";

import type { AgentRunResult } from "../../clients/backend/agent";
import {
  initialPaperAgentState,
  paperAgentHistory,
  paperAgentReducer,
  paperAgentRunRequest,
  pendingPaperAgentRetry,
  type PendingPaperAgentRun,
  type PaperAgentState,
} from "../../features/knowledge/paper/paper-agent";

const paper = { id: "paper:current-123", title: "Current Paper" };

function startedState(): PaperAgentState {
  return paperAgentReducer(initialPaperAgentState(paper.id), {
    type: "start",
    question: "这篇论文的核心方法是什么？",
    userId: "user-1",
    assistantId: "assistant-1",
  });
}

function result(overrides: Partial<AgentRunResult> = {}): AgentRunResult {
  return {
    status: "done",
    final_text: "核心方法见第 3 页。",
    turns: 2,
    duration_ms: 10,
    ...overrides,
  };
}

test("Paper Assistant uses the Agent client instead of the legacy Chat session", () => {
  const component = readFileSync("features/knowledge/paper/components/paper-assistant-panel.tsx", "utf8");
  const hook = readFileSync("features/knowledge/paper/use-paper-agent.ts", "utf8");

  assert.match(component, /usePaperAgent\(paper\)/);
  assert.doesNotMatch(component, /useChatSession|attachments:\s*\[\{\s*kind:\s*["']paper/);
  assert.match(hook, /streamAgentRun\(/);
});

test("Paper Agent request binds the exact paper id while the visible user turn stays unwrapped", () => {
  const question = "这篇论文的核心贡献是什么？";
  const state = paperAgentReducer(initialPaperAgentState(paper.id), {
    type: "start",
    question,
    userId: "user-1",
    assistantId: "assistant-1",
  });
  const request = paperAgentRunRequest(paper, question, []);

  assert.equal(state.turns[0].content, question);
  assert.doesNotMatch(state.turns[0].content, /paper_id|read_paper/);
  assert.match(request.prompt, /paper_id: paper:current-123/);
  assert.match(request.prompt, /read_paper/);
  assert.ok(request.prompt.includes(question));
});

test("Paper Agent retries the same unresolved request with its original key and body", () => {
  const operation: PendingPaperAgentRun = {
    question: "这篇论文的核心贡献是什么？",
    request: paperAgentRunRequest(paper, "这篇论文的核心贡献是什么？", []),
    idempotencyKey: "stable-paper-operation",
  };

  const pendingRuns = new Map([[operation.question, operation]]);
  assert.equal(pendingPaperAgentRetry(pendingRuns, operation.question), operation);
  assert.equal(pendingPaperAgentRetry(pendingRuns, "另一个问题"), null);
});

test("Paper Agent history follows the existing user/assistant protocol across turns", () => {
  let state = startedState();
  state = paperAgentReducer(state, {
    type: "result",
    assistantId: "assistant-1",
    result: result(),
  });

  assert.deepEqual(paperAgentHistory(state.turns), [
    { kind: "user", text: "这篇论文的核心方法是什么？" },
    {
      kind: "assistant",
      content: "核心方法见第 3 页。",
      reasoning: "",
      tool_calls: [],
      stop_reason: "stop",
    },
  ]);

  const followUp = paperAgentRunRequest(paper, "这个方法具体怎么实现？", state.turns);
  assert.deepEqual(followUp.history, paperAgentHistory(state.turns));
  assert.match(followUp.prompt, /paper_id: paper:current-123/);
});

test("Agent stream deltas update the active Assistant answer", () => {
  let state = startedState();
  state = paperAgentReducer(state, { type: "delta", assistantId: "assistant-1", text: "核心", turn: 2 });
  state = paperAgentReducer(state, { type: "delta", assistantId: "assistant-1", text: "方法", turn: 2 });
  assert.equal(state.turns[1].content, "核心方法");

  state = paperAgentReducer(state, { type: "delta", assistantId: "assistant-1", text: "最终回答", turn: 3 });
  assert.equal(state.turns[1].content, "最终回答");
});

test("Agent failures and aborts always leave the running state", () => {
  const failed = paperAgentReducer(startedState(), {
    type: "failure",
    assistantId: "assistant-1",
    message: "连接失败",
    requestId: "request-1",
    aborted: false,
  });
  assert.equal(failed.running, false);
  assert.equal(failed.turns[1].status, "error");
  assert.equal(failed.turns[1].error, "连接失败");
  assert.equal(failed.turns[1].requestId, "request-1");

  const aborted = paperAgentReducer(startedState(), {
    type: "failure",
    assistantId: "assistant-1",
    aborted: true,
  });
  assert.equal(aborted.running, false);
  assert.equal(aborted.turns[1].status, "stopped");
  assert.equal(aborted.turns[1].error, undefined);
});

test("final result replaces provisional text and PDF warnings are deduplicated", () => {
  let state = startedState();
  state = paperAgentReducer(state, { type: "delta", assistantId: "assistant-1", text: "Reading the paper", turn: 1 });
  for (let i = 0; i < 2; i++) state = paperAgentReducer(state, {
    type: "read_paper_end", assistantId: "assistant-1", failed: true, stillReading: false,
  });
  state = paperAgentReducer(state, { type: "result", assistantId: "assistant-1", result: result() });
  assert.equal(state.turns[1].content, "核心方法见第 3 页。");
  assert.equal(state.turns[1].warnings.length, 1);
  assert.equal(state.running, false);
});

test("read_paper tool failure remains visible instead of implying that the PDF was read", () => {
  let state = startedState();
  state = paperAgentReducer(state, { type: "read_paper_start" });
  assert.equal(state.activity, "reading_pdf");
  state = paperAgentReducer(state, {
    type: "read_paper_end",
    assistantId: "assistant-1",
    failed: true,
    stillReading: false,
  });
  assert.equal(state.activity, null);
  assert.match(state.turns[1].warnings[0], /PDF 读取失败/);
});

test("switching papers clears the previous paper conversation and binding", () => {
  const previous = startedState();
  const next = paperAgentReducer(previous, { type: "reset", paperId: "paper:next-456" });
  const request = paperAgentRunRequest({ id: next.paperId, title: "Next Paper" }, "这篇论文讲什么？", next.turns);

  assert.equal(next.paperId, "paper:next-456");
  assert.deepEqual(next.turns, []);
  assert.match(request.prompt, /paper_id: paper:next-456/);
  assert.doesNotMatch(request.prompt, /paper:current-123/);
});

test("paper assistant errors show the requestId kept on the client ApiError", () => {
  const bubble = readFileSync("features/knowledge/paper/components/error-bubble.tsx", "utf8");
  const assistant = readFileSync("features/knowledge/paper/components/paper-assistant-panel.tsx", "utf8");
  const http = readFileSync("clients/backend/http.ts", "utf8");
  assert.match(bubble, /requestId\?: string/);
  assert.match(bubble, /请求 ID：/);
  assert.match(bubble, /navigator\.clipboard\.writeText\(requestId\)/);
  assert.doesNotMatch(bubble, /\{code,\s*message\}/);
  assert.match(assistant, /requestId=\{turn\.requestId\}/);
  assert.match(http, /export function requestIdForApiError/);
  assert.match(http, /error instanceof ApiError \? error\.requestId/);
});


test("follow-up transcript retains all structured body and actual reference identifiers", () => {
  const message = { id: "m1", role: "assistant" as const, status: "done" as const,
    created_at: 1, schema_version: 1 as const,
    blocks: [{ id: "b1", type: "markdown" as const, content: "First [[cite:r1]]" },
      { id: "b2", type: "markdown" as const, content: "Second" }],
    references: [{ id: "r1", type: "paper" as const, title: "Actual paper", doi: "10.1/actual",
      url: "https://example.test/paper", entity_id: "paper:actual" }] };
  const state = paperAgentReducer(startedState(), { type: "result", assistantId: "assistant-1", result: result({ message }) });
  const history = paperAgentHistory(state.turns);
  const assistant = history.at(-1)!;
  assert.equal(assistant.kind, "assistant");
  assert.equal(Object.hasOwn(assistant, "blocks"), false);
  for (const value of ["First", "Second", "Actual paper", "10.1/actual", "https://example.test/paper", "paper:actual"])
    assert.ok(String(assistant.content).includes(value));
});
