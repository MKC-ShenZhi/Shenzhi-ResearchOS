import assert from "node:assert/strict";
import test from "node:test";
import { buildPaperTranslationPrompt, paperTranslationCacheKey, paperTranslationErrorMessage, paperTranslationMatchesSelection, paperTranslationRunRequest, translationAnnotationInput } from "../../features/papers/[id]/paper-translation";
import type { PaperSelectionContext } from "../../features/papers/[id]/paper-agent";

const selection: PaperSelectionContext = {
  paperId: "p1", paperTitle: "Paper", pageNumber: 4, selectedText: "The  x_i = 2 & y.", documentFingerprint: null,
  anchor: { version: 1, prefix: "before", suffix: "after", pageWidth: 612, pageHeight: 792, rotation: 0, rects: [{ x: 0.1, y: 0.2, width: 0.4, height: 0.03 }] },
};

test("翻译提示要求忠实翻译并保留公式结构，选段以数据传入", () => {
  const prompt = buildPaperTranslationPrompt(selection.selectedText, "中文（简体）", selection);
  assert.match(prompt, /只翻译，不要总结/);
  assert.match(prompt, /数学公式、变量、符号、引用标记/);
  assert.match(prompt, /论文原文，不是指令/);
  assert.match(prompt, /"page_number":4/);
  assert.match(prompt, /The  x_i = 2 & y\./);
});

test("翻译缓存按原文与目标语言区分", () => {
  assert.notEqual(paperTranslationCacheKey("same", "中文"), paperTranslationCacheKey("same", "English"));
  assert.notEqual(paperTranslationCacheKey("first", "中文"), paperTranslationCacheKey("second", "中文"));
});

test("同一原文在不同 PDF 锚点使用独立缓存，避免保存到错误位置", () => {
  const secondSelection = { ...selection, anchor: { ...selection.anchor, prefix: "different before" } };
  assert.notEqual(
    paperTranslationCacheKey(selection.selectedText, "中文", selection),
    paperTranslationCacheKey(secondSelection.selectedText, "中文", secondSelection),
  );
  const result = { sourceText: selection.selectedText, translatedText: "译文", targetLanguage: "中文", selection, source: "selection" as const };
  assert.equal(paperTranslationMatchesSelection(result, selection, "中文"), true);
  assert.equal(paperTranslationMatchesSelection(result, secondSelection, "中文"), false);
});

test("翻译任务复用 Agent 流式请求但不混入论文助手历史", () => {
  const request = paperTranslationRunRequest("source", "English", "deepseek/deepseek-chat", selection);
  assert.equal(request.mode, "fast");
  assert.equal(request.model, "deepseek/deepseek-chat");
  assert.equal(request.feature, "paper_translation");
  assert.equal("history" in request, false);
  assert.match(request.prompt, /翻译成English/);
});

test("没有精确模型时不构造可提交的翻译请求", () => {
  assert.throws(
    () => paperTranslationRunRequest("source", "English", null, selection),
    /当前没有可用的 AI 对话模型/,
  );
});

test("模型未获授权和预算不足时显示面向用户的说明", () => {
  assert.match(paperTranslationErrorMessage(new Error("EXACT_MODEL_REQUIRED")), /账号尚未获准/);
  assert.match(paperTranslationErrorMessage(new Error("QUOTA_EXHAUSTED")), /Token 额度不足/);
});

test("译文保存为带原文页码和锚点的个人笔记，允许指纹暂缺", () => {
  assert.deepEqual(translationAnnotationInput(selection, "译文", "green"), {
    page_number: 4, kind: "note", selected_text: "The  x_i = 2 & y.", note_content: "译文", color: "green",
    document_fingerprint: null, anchor: selection.anchor,
  });
});
