"use client";

import { useEffect, useRef, useState } from "react";
import { ArrowUp, Copy, Flag, FlaskConical, Info, Lightbulb, Sparkles, Square, Target, X } from "lucide-react";
import type { KnowledgePaperDetail } from "@/clients/knowledge";
import { useAuth } from "@/components/auth/auth-provider";
import { ErrorBubble } from "./error-bubble";
import { MarkdownContent } from "./markdown-content";
import { usePaperAgent } from "../use-paper-agent";
import { MessageRenderer } from "../../../agent-chat/components/message-renderer";
import { LatexRenderer } from "@/components/renderers/latex-renderer";
import type { PaperSelectionContext } from "../paper-agent";
import { paperTranslationCacheKey, paperTranslationMatchesSelection, translationAnnotationInput, type PaperTranslationResult, type TranslationStatus } from "../paper-translation";
import { usePaperAnnotations } from "../annotations/paper-annotations-context";

const PAPER_PROMPTS = [
  { icon: Target, text: "这篇论文主要解决什么问题？" },
  { icon: Lightbulb, text: "论文的核心贡献是什么？" },
  { icon: FlaskConical, text: "作者采用了什么方法？" },
  { icon: Flag, text: "这篇论文的主要结论是什么？" },
];
const PRESET_TRANSLATION_LANGUAGES = ["中文（简体）", "English", "日本語"];

export type PaperTranslationControls = {
  selection: PaperSelectionContext | null; onClearSelection: () => void;
  result: PaperTranslationResult | null; status: TranslationStatus; error: string | null;
  targetLanguage: string; setTargetLanguage: (language: string) => void;
  translate: (input: { sourceText: string; targetLanguage: string; source: "selection" | "abstract"; selection?: PaperSelectionContext }) => Promise<void>;
  cancel: () => void; onExpand: (result: PaperTranslationResult) => void; onSaved: () => void;
  onLocateSelection: (selection: PaperSelectionContext) => void;
  activeKey: string | null;
  getCached: (sourceText: string, language?: string, selection?: PaperSelectionContext) => PaperTranslationResult | null;
};

export function PaperAssistantPanel({ paper, selectionForQuestion, onRemoveQuestionSelection, translation }: {
  paper: KnowledgePaperDetail; selectionForQuestion: PaperSelectionContext | null;
  onRemoveQuestionSelection: () => void; translation: PaperTranslationControls;
}) {
  const [value, setValue] = useState("");
  const { turns, running, activity, send, stop } = usePaperAgent(paper);
  const { userId, create } = usePaperAnnotations();
  const { requireAuth } = useAuth();
  const [customLanguage, setCustomLanguage] = useState("");
  const [customLanguageOpen, setCustomLanguageOpen] = useState(false);
  const [saveStatus, setSaveStatus] = useState<string | null>(null);
  const selectionTranslationKey = translation.selection
    ? JSON.stringify([paper.id, paperTranslationCacheKey(translation.selection.selectedText, translation.targetLanguage, translation.selection)])
    : null;
  const selectionRequestActive = selectionTranslationKey !== null && translation.activeKey === selectionTranslationKey;
  const selectionStatus = selectionRequestActive ? translation.status : "idle";
  const selectionError = selectionRequestActive ? translation.error : null;
  const cachedSelectionTranslation = translation.selection
    ? translation.getCached(translation.selection.selectedText, translation.targetLanguage, translation.selection)
    : null;
  const activeSelectionTranslation = translation.selection
    ? (paperTranslationMatchesSelection(translation.result, translation.selection, translation.targetLanguage) ? translation.result : cachedSelectionTranslation)
    : null;
  const selectionTranslationCompleted = Boolean(cachedSelectionTranslation)
    || (selectionRequestActive && selectionStatus === "completed" && Boolean(activeSelectionTranslation));
  const threadRef = useRef<HTMLDivElement>(null);
  const nearBottom = useRef(true);
  const disabled = running;

  useEffect(() => {
    const node = threadRef.current;
    if (node && nearBottom.current) node.scrollTop = node.scrollHeight;
  }, [turns]);

  const submit = (question: string) => {
    if (disabled || !question.trim()) return;
    setValue("");
    nearBottom.current = true;
    const selection = selectionForQuestion;
    void send(question, selection ?? undefined);
    if (selection) onRemoveQuestionSelection();
    if (translation.selection) translation.onClearSelection();
  };

  return (
    <div className="flex h-full min-h-0 flex-col">
      <div ref={threadRef} onScroll={(event) => {
        const node = event.currentTarget;
        nearBottom.current = node.scrollHeight - node.scrollTop - node.clientHeight < 80;
      }} className="min-h-0 flex-1 space-y-4 overflow-y-auto p-4" aria-label="论文问答消息" aria-busy={running}>
        {turns.length === 0 && (
          <div className="flex min-h-full flex-col justify-center py-4">
            <div className="mb-5 flex flex-col items-center text-center">
              <span className="flex size-11 items-center justify-center rounded-2xl bg-primary-soft text-primary">
                <Sparkles className="size-5" />
              </span>
              <p className="mt-3 text-base font-semibold text-ink">向这篇论文提问</p>
              <p className="mt-1 text-xs text-muted">基于论文正文回答，点击下方问题快速开始</p>
            </div>
            <div className="grid grid-cols-2 gap-2">
              {PAPER_PROMPTS.map(({ icon: Icon, text }) => (
                <button
                  key={text}
                  type="button"
                  disabled={disabled}
                  onClick={() => submit(text)}
                  className="flex min-h-[4.5rem] flex-col items-start gap-2 rounded-xl border border-line bg-card p-3 text-left text-[13px] leading-5 text-ink-2 transition-colors hover:border-primary/40 hover:bg-primary-soft hover:text-primary disabled:opacity-50"
                >
                  <Icon className="size-4 text-primary" />
                  {text}
                </button>
              ))}
            </div>
          </div>
        )}
        {turns.map((turn) => (
          <div
            key={turn.localId}
            className={turn.role === "user"
              ? "ml-auto max-w-[88%] break-words rounded-xl bg-primary-soft p-3 text-sm text-ink-2"
              : "break-words text-sm leading-7 text-ink-2"}
          >
            {turn.role === "user"
              ? <p className="mb-1 text-xs font-semibold text-muted">你</p>
              : <p className="mb-2 flex items-center gap-1.5 text-xs font-semibold text-muted"><Sparkles className="size-3.5 text-primary" />Assistant</p>}
            {turn.role === "user" ? <><p className="whitespace-pre-wrap">{turn.content}</p>{turn.selection && <blockquote className="mt-2 rounded-md border-l-2 border-primary/50 bg-background p-2 text-xs leading-5 text-muted"><p>论文原文 · 第 {turn.selection.pageNumber} 页</p><p className="mt-1 whitespace-pre-wrap break-words">{turn.selection.selectedText}</p><button type="button" onClick={() => translation.onLocateSelection(turn.selection!)} className="mt-1 text-primary underline">定位原文</button></blockquote>}</> : <>
              {turn.structured?.message ? <MessageRenderer message={turn.structured.message}
                activeBlockId={turn.structured.activeBlockId} isStreaming={running && turn.status === "streaming"} />
                : turn.content && <MarkdownContent text={turn.content} />}
              {running && turn.status === "streaming" && !turn.content && !turn.structured?.message?.blocks.length && (
                <p role="status" className="animate-pulse">
                  {activity === "reading_pdf" ? "正在阅读论文 PDF…" : "正在分析问题…"}
                </p>
              )}
              {turn.warnings.map((warning) => <p key={warning} className="mt-2 text-xs text-muted">{warning}</p>)}
              {turn.error && <ErrorBubble message={turn.error} requestId={turn.requestId} canResume={false} onResume={() => {}} />}
              {turn.status === "stopped" && !turn.structured?.message && <p className="mt-2 text-xs text-muted">已停止生成</p>}
            </>}
          </div>
        ))}
      </div>
      <form className="shrink-0 px-4 pb-3 pt-2" onSubmit={(event) => { event.preventDefault(); submit(value); }}>
        {selectionForQuestion && <div className="mb-2 rounded-xl border border-primary/20 bg-primary-soft/50 p-3">
          <div className="flex items-start justify-between gap-2"><div className="min-w-0"><p className="text-[11px] font-medium text-primary">引用论文原文 · 第 {selectionForQuestion.pageNumber} 页</p><p className="mt-1 line-clamp-3 break-words text-xs leading-5 text-ink-2">{selectionForQuestion.selectedText}</p></div><button type="button" aria-label="移除原文引用" onClick={onRemoveQuestionSelection} className="rounded p-1 text-muted hover:bg-chip"><X className="size-4" /></button></div>
        </div>}
        {translation.selection && <div className="mb-2 space-y-2 rounded-xl border border-line bg-background p-3">
          <div className="flex items-start justify-between gap-2"><div className="min-w-0"><p className="text-[11px] font-medium text-primary">选段翻译 · 第 {translation.selection.pageNumber} 页</p><p className="mt-1 line-clamp-2 break-words text-xs leading-5 text-muted">{translation.selection.selectedText}</p></div><button type="button" aria-label="关闭翻译选段" onClick={translation.onClearSelection} className="rounded p-1 text-muted hover:bg-chip"><X className="size-4" /></button></div>
          <div className="flex flex-wrap items-center gap-2">
            <select aria-label="翻译目标语言" value={customLanguageOpen || !PRESET_TRANSLATION_LANGUAGES.includes(translation.targetLanguage) ? "custom" : translation.targetLanguage} onChange={(event) => { const next = event.target.value; if (next === "custom") { setCustomLanguageOpen(true); setCustomLanguage(PRESET_TRANSLATION_LANGUAGES.includes(translation.targetLanguage) ? "" : translation.targetLanguage); } else { setCustomLanguageOpen(false); translation.setTargetLanguage(next); } }} className="min-h-9 rounded-md border border-line bg-card px-2 text-xs"><option>中文（简体）</option><option>English</option><option>日本語</option><option value="custom">自定义语言…</option></select>
            {(customLanguageOpen || !PRESET_TRANSLATION_LANGUAGES.includes(translation.targetLanguage)) && <><input aria-label="自定义目标语言" value={customLanguage || (!PRESET_TRANSLATION_LANGUAGES.includes(translation.targetLanguage) ? translation.targetLanguage : "")} maxLength={80} onChange={(event) => setCustomLanguage(event.target.value)} placeholder="输入目标语言" className="min-h-9 min-w-0 flex-1 rounded-md border border-line bg-card px-2 text-xs" />{customLanguageOpen && <button type="button" disabled={!customLanguage.trim()} onClick={() => { const language = customLanguage.trim().slice(0, 80); translation.setTargetLanguage(language); setCustomLanguage(language); setCustomLanguageOpen(false); if (translation.selection) void translation.translate({ sourceText: translation.selection.selectedText, targetLanguage: language, source: "selection", selection: translation.selection }); }} className="min-h-9 rounded-md border border-line px-2 text-xs disabled:opacity-50">应用</button>}</>}
            <button type="button" disabled={!translation.targetLanguage.trim() || selectionStatus === "loading" || selectionStatus === "streaming"} onClick={() => { setSaveStatus(null); void translation.translate({ sourceText: translation.selection!.selectedText, targetLanguage: translation.targetLanguage, source: "selection", selection: translation.selection! }); }} className="min-h-9 rounded-md bg-primary px-3 text-xs font-medium text-primary-foreground disabled:opacity-50">{selectionStatus === "loading" || selectionStatus === "streaming" ? "正在翻译…" : selectionStatus === "error" ? "重试翻译" : "开始翻译"}</button>
            {(selectionStatus === "loading" || selectionStatus === "streaming") && <button type="button" onClick={translation.cancel} className="min-h-9 rounded-md border border-line px-3 text-xs">取消</button>}
          </div>
          {selectionError && <p role="alert" className="text-xs text-danger">{selectionError}</p>}
          {activeSelectionTranslation && <div className="space-y-2 border-t border-line pt-2">
            <div className="flex items-center justify-between gap-2"><span className="text-[11px] font-medium text-muted">译文 · AI 生成</span><button type="button" disabled={!selectionTranslationCompleted} onClick={() => void navigator.clipboard.writeText(activeSelectionTranslation.translatedText).then(() => setSaveStatus("译文已复制")).catch(() => setSaveStatus("复制失败，请检查浏览器权限"))} className="inline-flex min-h-8 items-center gap-1 rounded px-2 text-xs text-primary disabled:opacity-50"><Copy className="size-3.5" />复制</button></div>
            <LatexRenderer content={activeSelectionTranslation.translatedText} aria-label="选段译文" className="text-sm leading-6 text-ink-2" />
            <div className="flex flex-wrap gap-2"><button type="button" disabled={!selectionTranslationCompleted} onClick={() => translation.onExpand(activeSelectionTranslation)} className="min-h-9 rounded-md border border-line px-3 text-xs disabled:opacity-50">展开阅读</button><button type="button" disabled={!selectionTranslationCompleted} onClick={() => { if (!userId) { requireAuth({ notice: "登录后可将译文保存为论文笔记" }); return; } void create(translationAnnotationInput(translation.selection!, activeSelectionTranslation.translatedText)).then(() => { setSaveStatus("译文已保存到笔记"); translation.onSaved(); }).catch((reason) => setSaveStatus(reason instanceof Error ? reason.message : "保存笔记失败")); }} className="min-h-9 rounded-md border border-line px-3 text-xs disabled:opacity-50">保存为笔记</button></div>
            {saveStatus && <p role="status" className="text-xs text-muted">{saveStatus}</p>}
          </div>}
        </div>}
        <div className="rounded-2xl border border-line bg-card shadow-card transition-colors focus-within:border-primary/60">
          <textarea aria-label="向论文 Assistant 提问" placeholder="询问这篇论文的正文内容…" maxLength={2000} rows={3} value={value} disabled={disabled} onChange={(event) => setValue(event.target.value)} className="block w-full resize-none bg-transparent px-3.5 pt-3 text-base outline-none placeholder:text-faint disabled:opacity-50 sm:text-sm" />
          <div className="flex justify-end px-2 pb-2">
            {running ? (
              <button type="button" onClick={stop} aria-label="停止生成" title="停止生成" className="flex size-8 items-center justify-center rounded-full bg-ink text-card transition-colors hover:bg-ink/90">
                <Square className="size-3 fill-current" />
              </button>
            ) : (
              <button type="submit" aria-label="发送" title="发送" disabled={disabled || !value.trim()} className="flex size-8 items-center justify-center rounded-full bg-primary text-primary-foreground transition-colors hover:bg-primary-deep disabled:cursor-not-allowed disabled:bg-chip disabled:text-faint">
                <ArrowUp className="size-4" strokeWidth={2.5} />
              </button>
            )}
          </div>
        </div>
        <p className="mt-2 flex items-start gap-1 text-[11px] leading-4 text-faint">
          <Info className="mt-px size-3 shrink-0" />
          Assistant 可读取当前论文 PDF 并根据正文回答问题；扫描件、图表和图片中的内容可能无法识别。
        </p>
      </form>
    </div>
  );
}
