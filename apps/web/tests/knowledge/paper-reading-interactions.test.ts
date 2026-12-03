import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import test from "node:test";
import { createPaperReadTracker } from "../../features/papers/[id]/paper-audio-guide";
import { normalizePaperTranslationText } from "../../features/papers/[id]/paper-translation";

const detailPage = readFileSync("features/papers/[id]/PaperDetailPage.tsx", "utf8");
const translationHook = readFileSync("features/papers/[id]/use-paper-translation.ts", "utf8");
const translationPopover = readFileSync("features/papers/[id]/components/paper-translation-popover.tsx", "utf8");
const assistantPanel = readFileSync("features/papers/[id]/components/paper-assistant-panel.tsx", "utf8");
const styles = readFileSync("styles/globals.css", "utf8");

function bodyOf(name: string) {
  const start = detailPage.indexOf(`const ${name} =`);
  assert.notEqual(start, -1, `missing ${name}`);
  const end = detailPage.indexOf("\n  };", start);
  assert.notEqual(end, -1, `missing end of ${name}`);
  return detailPage.slice(start, end);
}

test("切换到选段问答时关闭展开译文并废弃旧恢复快照", () => {
  const ask = bodyOf("handleAskSelection");
  assert.match(ask, /setExpandedTranslation\(null\)/);
  assert.match(ask, /expandedTranslationUiRef\.current\s*=\s*\{\s*rightPanelTab:\s*"assistant"/);
});

test("新选段翻译关闭旧译文时不会留下过期恢复快照", () => {
  const translate = bodyOf("handleTranslateSelection");
  assert.match(translate, /if \(expandedTranslation\) closeExpandedTranslation\(\)/);
});

test("专注模式音频入口展开已收起的 Assistant", () => {
  const showAudio = bodyOf("showAudioGuide");
  assert.match(showAudio, /setAssistantCollapsed\(false\)/);
});

test("翻译缓存命中之前先中止并清空旧请求", () => {
  const cacheLookup = translationHook.indexOf("const cached = cacheRef.current.get(key)");
  const abortPrevious = translationHook.indexOf("abortRef.current?.abort()", translationHook.indexOf("const translate ="));
  assert.ok(abortPrevious >= 0 && abortPrevious < cacheLookup);
});

test("摘要译文会移除模型添加的翻译说明前言", () => {
  const raw = "我将这段论文原文翻译成中文（简体），只做翻译，不总结、不解释。\n\n——\n\n我们将遮挡推理识别为 3D 布局条件生成中的一个基础但长期被忽视的方面。";
  assert.equal(normalizePaperTranslationText(raw), "我们将遮挡推理识别为 3D 布局条件生成中的一个基础但长期被忽视的方面。");
});

test("PDF 浮卡和论文助手共用可访问的胶囊语言选择器", () => {
  assert.match(translationPopover, /<TranslationLanguagePicker/);
  assert.match(assistantPanel, /<TranslationLanguagePicker/);
  assert.doesNotMatch(translationPopover, /<select[\s\S]*?翻译目标语言/);
  assert.doesNotMatch(assistantPanel, /<select[\s\S]*?翻译目标语言/);
});

test("专注阅读在桌面始终覆盖 Assistant 收起列规则", () => {
  const focusRule = styles.lastIndexOf('.paper-detail-layout[data-focus-reading="true"][data-assistant-collapsed="true"]');
  const collapsedRule = styles.lastIndexOf('.paper-detail-layout[data-assistant-collapsed="true"]');
  assert.ok(focusRule > collapsedRule, "combined focus/collapsed rule must come after collapsed grid rule");
  assert.match(styles.slice(focusRule), /grid-template-columns:\s*minmax\(0,\s*1fr\)/);
});

test("音频导读只接受当前论文 read_paper 成功结束后的稿件", () => {
  const tracker = createPaperReadTracker("paper-1");
  tracker.onToolCall({ toolCallId: "wrong", name: "read_paper", arguments: JSON.stringify({ paper_id: "paper-2" }) });
  tracker.onToolEnd("wrong", false);
  assert.equal(tracker.hasSuccessfulRead(), false);

  tracker.onToolCall({ toolCallId: "failed", name: "read_paper", arguments: JSON.stringify({ paper_id: "paper-1" }) });
  tracker.onToolEnd("failed", true);
  assert.equal(tracker.hasSuccessfulRead(), false);

  tracker.onToolCall({ toolCallId: "ok", name: "read_paper", arguments: JSON.stringify({ paper_id: "paper-1" }) });
  tracker.onToolEnd("ok", false);
  assert.equal(tracker.hasSuccessfulRead(), true);
});

test("音频导读 Hook 连接 read_paper 追踪并拒绝无读取证据的终稿", () => {
  const audioHook = readFileSync("features/papers/[id]/use-paper-audio-guide.ts", "utf8");
  assert.match(audioHook, /createPaperReadTracker\(paper\.id\)/);
  assert.match(audioHook, /readTracker\.onToolCall/);
  assert.match(audioHook, /readTracker\.onToolEnd/);
  assert.match(audioHook, /hasSuccessfulRead\(\)/);
});

test("音频导读身份或论文切换时，不在副作用中同步重置 React 状态", () => {
  const audioHook = readFileSync("features/papers/[id]/use-paper-audio-guide.ts", "utf8");
  const resetEffect = audioHook.slice(audioHook.indexOf("useEffect(() =>"), audioHook.indexOf("const generateScript"));
  assert.doesNotMatch(resetEffect, /releaseAudio\(\)|setScript\(|setError\(|setStatus\(/);
});
