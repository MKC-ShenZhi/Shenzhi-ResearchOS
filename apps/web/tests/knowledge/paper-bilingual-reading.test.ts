import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import test from "node:test";

const detailPage = readFileSync("features/papers/[id]/PaperDetailPage.tsx", "utf8");
const translationHook = readFileSync("features/papers/[id]/use-paper-translation.ts", "utf8");
const abstractView = readFileSync("features/papers/[id]/components/paper-abstract-view.tsx", "utf8");
const infoPanel = readFileSync("features/papers/[id]/components/paper-info-panel.tsx", "utf8");
const rightPanel = readFileSync("features/papers/[id]/components/right-panel.tsx", "utf8");
const translationView = readFileSync("features/papers/[id]/components/paper-translation-view.tsx", "utf8");
const assistantPanel = readFileSync("features/papers/[id]/components/paper-assistant-panel.tsx", "utf8");

test("摘要区与论文信息面板共享同一个三态双语阅读模式", () => {
  assert.match(detailPage, /const \[translationMode, setTranslationMode\] = useState<TranslationMode>/);
  assert.match(detailPage, /translationMode=\{translationMode\} onTranslationModeChange=\{handleTranslationModeChange\}/);
  for (const source of [abstractView, infoPanel]) {
    assert.match(source, /\[\s*\["original", "原文"\], \["translated", "中文"\], \["bilingual", "双语"\]\s*\]/);
    assert.match(source, /aria-pressed=\{translationMode === mode\}/);
  }
});

test("摘要翻译复用缓存，缺失和失败时保留原文", () => {
  assert.match(detailPage, /if \(mode === "original" \|\| !abstract\) return/);
  assert.match(detailPage, /if \(cached\) return/);
  assert.match(detailPage, /translation\.getCached\(summaryText, ABSTRACT_TRANSLATION_LANGUAGE\)/);
  assert.match(abstractView, /AI 生成/);
  assert.match(abstractView, /translationMode === "original" \|\| translationMode === "bilingual"/);
  assert.match(abstractView, /摘要翻译失败，仍可阅读原文/);
  assert.match(abstractView, /当前论文暂无摘要/);
});

test("论文摘要加载后预热简体中文翻译，模式切换复用同一请求且不与选段语言串用", () => {
  assert.match(detailPage, /const ABSTRACT_TRANSLATION_LANGUAGE = "中文（简体）"/);
  assert.match(detailPage, /void translatePaperText\(\{ sourceText: summaryText, targetLanguage: ABSTRACT_TRANSLATION_LANGUAGE, source: "abstract" \}\)/);
  assert.match(detailPage, /translation\.getCached\(summaryText, ABSTRACT_TRANSLATION_LANGUAGE\)/);
  assert.match(detailPage, /targetLanguage: ABSTRACT_TRANSLATION_LANGUAGE, source: "abstract"/);
  assert.match(detailPage, /summaryKey = JSON\.stringify\(\[paperId, paperTranslationCacheKey\(summaryText, ABSTRACT_TRANSLATION_LANGUAGE\)\]\)/);
  assert.match(translationHook, /inFlightRef/);
  assert.match(translationHook, /inFlightRef\.current\?\.key === key/);
});

test("展开译文使用独立视图，助手保留挂载且关闭后恢复原标签", () => {
  assert.match(rightPanel, /<PaperAssistantPanel paper=\{paper\} selectionForQuestion=/);
  assert.match(rightPanel, /expandedTranslation \? "hidden"/);
  assert.match(rightPanel, /<PaperTranslationView translation=\{expandedTranslation\} onClose=\{onCloseTranslation\}/);
  assert.match(detailPage, /expandedTranslationUiRef\.current = \{ rightPanelTab, mobilePanel, focusReading \}/);
  assert.match(detailPage, /setRightPanelTab\(previous\.rightPanelTab\)/);
  assert.match(detailPage, /setFocusReading\(previous\.focusReading\)/);
  assert.match(detailPage, /setExpandedTranslation\(result\)/);
  assert.match(translationView, /原文对照/);
  assert.match(translationView, /仅译文/);
});

test("选段翻译只展示当前锚点的结果，流式译文完成后才能复制、展开或保存", () => {
  assert.match(assistantPanel, /translation\.activeKey === selectionTranslationKey/);
  assert.match(assistantPanel, /paperTranslationMatchesSelection\(translation\.result, translation\.selection/);
  assert.match(assistantPanel, /disabled=\{!selectionTranslationCompleted\}/g);
  assert.match(assistantPanel, /translationAnnotationInput\(translation\.selection!, activeSelectionTranslation\.translatedText\)/);
});
