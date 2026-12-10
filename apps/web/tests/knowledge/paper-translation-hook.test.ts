import assert from "node:assert/strict";
import { JSDOM } from "jsdom";
import { createRequire } from "node:module";
import test from "node:test";
import { act, createElement } from "react";
import { createRoot } from "react-dom/client";
import type { PaperTranslationResult } from "../../features/knowledge/paper/paper-translation";
import type { PaperSelectionContext } from "../../features/knowledge/paper/paper-agent";

type TranslationRequest = {
  paperId: string;
  userId: string;
  input: { sourceText: string; targetLanguage: string; source: "selection" | "abstract" };
  signal: AbortSignal;
};
type TranslationResponse = { translated_text: string };
type TranslationHook = {
  status: string;
  result: PaperTranslationResult | null;
  translate: (input: {
    sourceText: string;
    targetLanguage: string;
    source: "selection" | "abstract";
    selection?: PaperSelectionContext;
  }) => Promise<void>;
  cancel: () => void;
  getCached: (sourceText: string, language?: string, selection?: PaperSelectionContext) => PaperTranslationResult | null;
};
type DeferredTranslation = TranslationRequest & {
  resolve: (value: TranslationResponse) => void;
};

const dom = new JSDOM("<!doctype html><html><body></body></html>", { url: "http://localhost" });
Object.assign(globalThis, {
  window: dom.window,
  document: dom.window.document,
  localStorage: dom.window.localStorage,
  Event: dom.window.Event,
  IS_REACT_ACT_ENVIRONMENT: true,
});

const nodeRequire = createRequire(`${process.cwd()}/package.json`);
const moduleLoader = nodeRequire("node:module") as {
  _resolveFilename: (...args: unknown[]) => string;
};
const resolveFilename = moduleLoader._resolveFilename;
moduleLoader._resolveFilename = function (request: unknown, ...args: unknown[]) {
  if (typeof request === "string" && request.startsWith("@/")) {
    request = `${process.cwd()}/.next/test-output/${request.slice(2)}`;
  }
  return resolveFilename.call(this, request, ...args);
};
const translationClient = nodeRequire("@/clients/backend/paper-translation") as {
  translatePaperText: (...args: [string, string, TranslationRequest["input"], AbortSignal]) => Promise<TranslationResponse>;
};
const { usePaperTranslation } = nodeRequire(`${process.cwd()}/.next/test-output/features/knowledge/paper/use-paper-translation.js`) as {
  usePaperTranslation: (paperId: string, userId: string | null) => TranslationHook;
};
moduleLoader._resolveFilename = resolveFilename;

function createHarness(initialUserId = "user-a") {
  const container = document.createElement("div");
  document.body.append(container);
  const root = createRoot(container);
  let hook: TranslationHook | null = null;
  let userId = initialUserId;

  function Harness() {
    hook = usePaperTranslation("paper-1", userId);
    return null;
  }

  const render = async () => act(async () => { root.render(createElement(Harness)); });
  const setUser = async (nextUserId: string) => {
    userId = nextUserId;
    await render();
  };
  const unmount = async () => {
    await act(async () => { root.unmount(); });
    container.remove();
  };

  return {
    get current() {
      assert.ok(hook, "hook must be mounted");
      return hook;
    },
    render,
    setUser,
    unmount,
  };
}

function deferredTranslator() {
  const requests: DeferredTranslation[] = [];
  translationClient.translatePaperText = (paperId, userId, input, signal) => new Promise((resolve) => {
    requests.push({ paperId, userId, input, signal, resolve });
  });
  return requests;
}

test("相同在途选段请求只发送一次，发送文本裁剪但结果身份保留原文", async () => {
  const requests = deferredTranslator();
  const harness = createHarness();
  try {
    await harness.render();
    const input = { sourceText: "  theorem  ", targetLanguage: "中文（简体）", source: "selection" as const };
    let firstRequest: Promise<void> | undefined;
    await act(async () => { firstRequest = harness.current.translate(input); });
    await harness.current.translate(input);

    assert.equal(requests.length, 1);
    assert.equal(requests[0].input.sourceText, "theorem");
    requests[0].resolve({ translated_text: "定理" });
    await act(async () => { await firstRequest; });

    assert.equal(harness.current.result?.sourceText, "  theorem  ");
    assert.equal(harness.current.getCached("  theorem  ")?.translatedText, "定理");
    assert.equal(harness.current.getCached("theorem"), null);
  } finally {
    await harness.unmount();
  }
});

test("PDF 选区翻译发送清理后的文本，但结果仍关联原始选区", async () => {
  const requests = deferredTranslator();
  const harness = createHarness();
  const original = "Text-based metrics com-\nputes overlap.\nSecond line.";
  try {
    await harness.render();
    let request: Promise<void> | undefined;
    await act(async () => {
      request = harness.current.translate({ sourceText: original, targetLanguage: "中文", source: "selection" });
    });

    assert.equal(requests[0].input.sourceText, "Text-based metrics computes overlap. Second line.");
    requests[0].resolve({ translated_text: "基于文本的指标计算重叠。" });
    await act(async () => { await request; });
    assert.equal(harness.current.result?.sourceText, original);
  } finally {
    await harness.unmount();
  }
});

test("取消会中止请求并丢弃晚到译文", async () => {
  const requests = deferredTranslator();
  const harness = createHarness();
  try {
    await harness.render();
    let request: Promise<void> | undefined;
    await act(async () => {
      request = harness.current.translate({ sourceText: "paragraph", targetLanguage: "中文", source: "abstract" });
    });
    await act(async () => { harness.current.cancel(); });

    assert.equal(requests[0].signal.aborted, true);
    requests[0].resolve({ translated_text: "不应显示" });
    await act(async () => { await request; });
    assert.equal(harness.current.status, "idle");
    assert.equal(harness.current.result, null);
  } finally {
    await harness.unmount();
  }
});

test("切换账号会中止旧请求、忽略旧响应并清除旧账号缓存", async () => {
  const requests = deferredTranslator();
  const harness = createHarness();
  try {
    await harness.render();
    let oldRequest: Promise<void> | undefined;
    await act(async () => {
      oldRequest = harness.current.translate({ sourceText: "same paragraph", targetLanguage: "中文", source: "abstract" });
    });
    await harness.setUser("user-b");

    assert.equal(requests[0].signal.aborted, true);
    requests[0].resolve({ translated_text: "旧账号译文" });
    await act(async () => { await oldRequest; });
    assert.equal(harness.current.result, null);
    assert.equal(harness.current.getCached("same paragraph"), null);

    let newRequest: Promise<void> | undefined;
    await act(async () => {
      newRequest = harness.current.translate({ sourceText: "same paragraph", targetLanguage: "中文", source: "abstract" });
    });
    assert.equal(requests.length, 2);
    assert.equal(requests[1].userId, "user-b");
    requests[1].resolve({ translated_text: "新账号译文" });
    await act(async () => { await newRequest; });
    const newResult = harness.current.result as PaperTranslationResult | null;
    assert.equal(newResult?.translatedText, "新账号译文");
  } finally {
    await harness.unmount();
  }
});
