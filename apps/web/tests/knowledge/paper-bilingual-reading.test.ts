import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import test from "node:test";

const detailPage = readFileSync("features/knowledge/paper/PaperDetailPage.tsx", "utf8");
const translationHook = readFileSync("features/knowledge/paper/use-paper-translation.ts", "utf8");
const abstractView = readFileSync("features/knowledge/paper/components/paper-abstract-view.tsx", "utf8");
const rightPanel = readFileSync("features/knowledge/paper/components/right-panel.tsx", "utf8");
const translationView = readFileSync("features/knowledge/paper/components/paper-translation-view.tsx", "utf8");
const translationPopover = readFileSync("features/knowledge/paper/components/paper-translation-popover.tsx", "utf8");

test("摘要区提供三态双语阅读模式", () => {
  assert.match(detailPage, /const \[translationMode, setTranslationMode\] = useState<TranslationMode>/);
  assert.match(detailPage, /translationMode=\{translationMode\}\s+onTranslationModeChange=\{handleTranslationModeChange\}/);
  assert.match(abstractView, /\[\s*\["original", "原文"\], \["translated", "中文"\], \["bilingual", "双语"\]\s*\]/);
  assert.match(abstractView, /aria-pressed=\{translationMode === mode\}/);
});

test("摘要翻译复用缓存，缺失和失败时保留原文", () => {
  assert.match(detailPage, /if \(mode === "original" \|\| !abstract\) return/);
  assert.match(detailPage, /if \(cached\) return/);
  assert.match(detailPage, /translation\.getCached\(summaryText, ABSTRACT_TRANSLATION_LANGUAGE\)/);
  assert.match(abstractView, /译文/);
  assert.match(abstractView, /translationMode === "original" \|\| translationMode === "bilingual"/);
  assert.match(abstractView, /摘要翻译失败，仍可阅读原文/);
  assert.match(abstractView, /当前论文暂无摘要/);
});

test("论文摘要翻译按需请求，模式切换复用缓存且不与选段语言串用", () => {
  assert.match(detailPage, /const ABSTRACT_TRANSLATION_LANGUAGE = "中文（简体）"/);
  assert.match(detailPage, /translation\.getCached\(summaryText, ABSTRACT_TRANSLATION_LANGUAGE\)/);
  assert.match(detailPage, /targetLanguage: ABSTRACT_TRANSLATION_LANGUAGE, source: "abstract"/);
  assert.match(detailPage, /summaryKey = JSON\.stringify\(\[paperId, paperTranslationCacheKey\(summaryText, ABSTRACT_TRANSLATION_LANGUAGE\)\]\)/);
  assert.doesNotMatch(translationHook, /streamAgentRun|fetchAgentConfig/);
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
  assert.match(translationPopover, /paperTranslationMatchesSelection\(controls\.result, selection, controls\.targetLanguage\)/);
  assert.match(translationPopover, /controls\.activeKey === requestKey/);
  assert.match(translationPopover, /const completed = Boolean\(current && \(cached \|\| \(active && controls\.status === "completed"\)\)\)/);
  assert.match(translationPopover, /if \(!current \|\| !completed \|\| savingNote\) return/);
  assert.match(translationPopover, /translationAnnotationInput\(selection, current\.translatedText\)/);
  assert.match(translationPopover, /completed && <button[\s\S]*?clipboard\.writeText/);
  assert.match(translationPopover, /completed && <div[\s\S]*?onExpand\(current\)[\s\S]*?saveAsNote\(\)/);
});
