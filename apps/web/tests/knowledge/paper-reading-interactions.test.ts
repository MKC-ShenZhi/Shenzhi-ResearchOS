import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import test from "node:test";
import { createPaperReadTracker } from "../../features/knowledge/paper/paper-audio-guide";

const detailPage = readFileSync("features/knowledge/paper/PaperDetailPage.tsx", "utf8");
const translationHook = readFileSync("features/knowledge/paper/use-paper-translation.ts", "utf8");
const translationClient = readFileSync("clients/backend/paper-translation.ts", "utf8");
const translationPopover = readFileSync("features/knowledge/paper/components/paper-translation-popover.tsx", "utf8");
const assistantPanel = readFileSync("features/knowledge/paper/components/paper-assistant-panel.tsx", "utf8");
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

test("普通翻译脱离 Agent 且摘要不会自动请求未配置的翻译服务", () => {
  assert.doesNotMatch(translationHook, /streamAgentRun|fetchAgentConfig/);
  assert.match(translationHook, /translatePaperText/);
  assert.match(translationHook, /AbortController/);
  assert.doesNotMatch(detailPage, /prewarm|prewarmedSummaryKeyRef/);
});

test("相同翻译请求在途去重且只在结束后清理自身记录", () => {
  assert.match(translationHook, /inFlightRef\.current\?\.key === cacheKey/);
  assert.match(translationHook, /!inFlightRef\.current\.controller\.signal\.aborted/);
  assert.match(translationHook, /inFlightRef\.current\?\.controller === controller/);
});

test("选段结果保留原始文本身份，切换账号清理翻译页面状态", () => {
  assert.match(translationHook, /const originalText = input\.sourceText/);
  assert.match(translationHook, /const requestText = \(input\.source === "selection" \? normalizePdfSelectionText\(originalText\) : originalText\)\.trim\(\)/);
  assert.match(translationHook, /sourceText: originalText/);
  assert.match(detailPage, /activeTranslationUserRef/);
  assert.match(detailPage, /setExpandedTranslation\(null\)/);
  assert.match(detailPage, /setTranslationSelection\(null\)/);
});

test("论文翻译请求使用独立且长于 Backend 总时限的 HTTP 超时", () => {
  assert.match(translationClient, /},\s*['"]?v1['"]?,\s*100_000\)/);
});

test("选段翻译在 PDF 浮卡使用语言选择器，助手保留问答职责", () => {
  assert.match(translationPopover, /<TranslationLanguagePicker/);
  assert.doesNotMatch(assistantPanel, /<TranslationLanguagePicker/);
  assert.match(assistantPanel, /向论文 Assistant 提问/);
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
  const audioHook = readFileSync("features/knowledge/paper/use-paper-audio-guide.ts", "utf8");
  assert.match(audioHook, /createPaperReadTracker\(paper\.id\)/);
  assert.match(audioHook, /readTracker\.onToolCall/);
  assert.match(audioHook, /readTracker\.onToolEnd/);
  assert.match(audioHook, /hasSuccessfulRead\(\)/);
});

test("音频导读身份或论文切换时，不在副作用中同步重置 React 状态", () => {
  const audioHook = readFileSync("features/knowledge/paper/use-paper-audio-guide.ts", "utf8");
  const resetEffect = audioHook.slice(audioHook.indexOf("useEffect(() =>"), audioHook.indexOf("const generateScript"));
  assert.doesNotMatch(resetEffect, /releaseAudio\(\)|setScript\(|setError\(|setStatus\(/);
});
