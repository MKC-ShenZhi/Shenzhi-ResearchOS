import assert from "node:assert/strict";
import test from "node:test";
import { normalizePdfSelectionText, paperTranslationCacheKey, paperTranslationMatchesSelection, translationAnnotationInput } from "../../features/knowledge/paper/paper-translation";
import type { PaperSelectionContext } from "../../features/knowledge/paper/paper-agent";

const selection: PaperSelectionContext = {
  paperId: "p1", paperTitle: "Paper", pageNumber: 4, selectedText: "The  x_i = 2 & y.", documentFingerprint: null,
  anchor: { version: 1, prefix: "before", suffix: "after", pageWidth: 612, pageHeight: 792, rotation: 0, rects: [{ x: 0.1, y: 0.2, width: 0.4, height: 0.03 }] },
};

test("翻译缓存按原文与目标语言区分", () => {
  assert.notEqual(paperTranslationCacheKey("same", "中文"), paperTranslationCacheKey("same", "English"));
  assert.notEqual(paperTranslationCacheKey("first", "中文"), paperTranslationCacheKey("second", "中文"));
});

test("PDF 翻译请求合并行末断词和单行换行，同时保留段落与普通连字符", () => {
  assert.equal(
    normalizePdfSelectionText("Text-based metrics com-\nputes n-gram overlap.\nWhile long-term systems work.\n\nSecond paragraph."),
    "Text-based metrics computes n-gram overlap. While long-term systems work.\n\nSecond paragraph.",
  );
});

test("PDF 软连字符断词在翻译请求中合并", () => {
  assert.equal(normalizePdfSelectionText("fac\u00ad\ntual errors"), "factual errors");
});

test("原文摘录清理示例中的 PDF 断词，且不会改写锚点使用的原始文本", () => {
  const rawExcerpt = "Multimodal Au-\ntomatic Evaluation aggregates scores.\nThe method re-\ntains known limitations.";
  assert.equal(normalizePdfSelectionText(rawExcerpt), "Multimodal Automatic Evaluation aggregates scores. The method retains known limitations.");
  assert.equal(selection.selectedText, "The  x_i = 2 & y.");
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

test("译文保存为带原文页码和锚点的个人笔记，允许指纹暂缺", () => {
  assert.deepEqual(translationAnnotationInput(selection, "译文", "green"), {
    page_number: 4, kind: "note", selected_text: "The  x_i = 2 & y.", note_content: "译文", color: "green",
    document_fingerprint: null, anchor: selection.anchor,
  });
});
