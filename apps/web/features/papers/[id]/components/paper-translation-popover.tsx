"use client";

import { useCallback, useLayoutEffect, useRef, useState } from "react";
import { createPortal } from "react-dom";
import { Copy, Pin, X } from "lucide-react";
import { LatexRenderer } from "@/components/renderers/latex-renderer";
import type { PaperSelectionContext } from "../paper-agent";
import { paperTranslationCacheKey, paperTranslationMatchesSelection, type PaperTranslationResult, type TranslationStatus } from "../paper-translation";

const LANGUAGES = ["中文（简体）", "English", "日本語"] as const;

export type PaperTranslationPopoverControls = {
  targetLanguage: string;
  setTargetLanguage: (language: string) => void;
  translate: (input: { sourceText: string; targetLanguage: string; source: "selection"; selection: PaperSelectionContext }) => Promise<void>;
  cancel: () => void;
  status: TranslationStatus;
  activeKey: string | null;
  error: string | null;
  result: PaperTranslationResult | null;
  getCached: (sourceText: string, language?: string, selection?: PaperSelectionContext) => PaperTranslationResult | null;
};

function clamp(value: number, min: number, max: number) {
  return Math.min(Math.max(value, min), Math.max(min, max));
}

export function PaperTranslationPopover({
  selection,
  controls,
  readerRef,
  onExpand,
  onClose,
}: {
  selection: PaperSelectionContext | null;
  controls: PaperTranslationPopoverControls;
  readerRef: { current: HTMLElement | null };
  onExpand: (result: PaperTranslationResult) => void;
  onClose: () => void;
}) {
  const cardRef = useRef<HTMLDivElement>(null);
  const [position, setPosition] = useState<{ left: number; top: number } | null>(null);
  const [pinned, setPinned] = useState(false);
  const [copyStatus, setCopyStatus] = useState<string | null>(null);
  const [customLanguage, setCustomLanguage] = useState("");
  const [languageDraft, setLanguageDraft] = useState("");
  const [editingCustom, setEditingCustom] = useState(false);

  const measure = useCallback(() => {
    if (!selection || typeof window === "undefined") return;
    const reader = readerRef.current;
    const card = cardRef.current;
    if (!reader || !card) return;
    const bounds = reader.getBoundingClientRect();
    const page = reader.querySelector<HTMLElement>(`[data-pdf-page-number="${selection.pageNumber}"]`);
    const pageRect = page?.getBoundingClientRect();
    const anchor = selection.anchor.rects[0];
    const cardRect = card.getBoundingClientRect();
    const gutter = 12;
    let left = pinned
      ? bounds.right - cardRect.width - gutter
      : pageRect && anchor
        ? pageRect.left + anchor.x * pageRect.width
        : bounds.left + gutter;
    let top = pinned
      ? bounds.top + gutter
      : pageRect && anchor
        ? pageRect.top + (anchor.y + anchor.height) * pageRect.height + gutter
        : bounds.top + gutter;
    if (!pinned && top + cardRect.height > bounds.bottom - gutter && pageRect && anchor) {
      top = pageRect.top + anchor.y * pageRect.height - cardRect.height - gutter;
    }
    left = clamp(left, bounds.left + gutter, bounds.right - cardRect.width - gutter);
    top = clamp(top, bounds.top + gutter, bounds.bottom - cardRect.height - gutter);
    setPosition({ left, top });
  }, [pinned, readerRef, selection]);

  useLayoutEffect(() => {
    if (!selection) {
      setPosition(null);
      setPinned(false);
      return;
    }
    const frame = requestAnimationFrame(measure);
    const observer = new ResizeObserver(measure);
    if (readerRef.current) observer.observe(readerRef.current);
    if (cardRef.current) observer.observe(cardRef.current);
    window.addEventListener("scroll", measure, true);
    window.addEventListener("resize", measure);
    window.visualViewport?.addEventListener("scroll", measure);
    window.visualViewport?.addEventListener("resize", measure);
    return () => {
      cancelAnimationFrame(frame);
      observer.disconnect();
      window.removeEventListener("scroll", measure, true);
      window.removeEventListener("resize", measure);
      window.visualViewport?.removeEventListener("scroll", measure);
      window.visualViewport?.removeEventListener("resize", measure);
    };
  }, [measure, readerRef, selection]);

  useLayoutEffect(() => {
    if (!selection) return;
    const frame = requestAnimationFrame(measure);
    return () => cancelAnimationFrame(frame);
  }, [controls.status, controls.result?.translatedText, selection, measure]);

  if (!selection || typeof document === "undefined") return null;
  const cached = controls.getCached(selection.selectedText, controls.targetLanguage, selection);
  const current = paperTranslationMatchesSelection(controls.result, selection, controls.targetLanguage)
    ? controls.result
    : cached;
  const requestKey = JSON.stringify([selection.paperId, paperTranslationCacheKey(selection.selectedText, controls.targetLanguage, selection)]);
  const active = controls.activeKey === requestKey;
  const loading = active && (controls.status === "loading" || controls.status === "streaming");
  const completed = Boolean(current && (cached || (active && controls.status === "completed")));
  const failure = active && controls.status === "error";

  const start = () => {
    void controls.translate({ sourceText: selection.selectedText, targetLanguage: controls.targetLanguage, source: "selection", selection });
  };
  const applyCustomLanguage = () => {
    const next = languageDraft.trim().slice(0, 80);
    if (!next) return;
    setCustomLanguage(next);
    controls.setTargetLanguage(next);
    void controls.translate({ sourceText: selection.selectedText, targetLanguage: next, source: "selection", selection });
  };

  return createPortal(
    <div
      ref={cardRef}
      role="dialog"
      aria-label="选段译文"
      data-paper-translation-popover="true"
      className="fixed z-[80] w-[min(24rem,calc(100vw-24px))] max-h-[min(70vh,34rem)] overflow-y-auto rounded-xl border border-line bg-card p-3 text-ink shadow-pop"
      style={{ left: position?.left ?? -10_000, top: position?.top ?? -10_000, visibility: position ? "visible" : "hidden" }}
      onKeyDown={(event) => {
        if (event.key === "Escape") {
          event.preventDefault();
          event.stopPropagation();
          onClose();
        }
      }}
    >
      <header className="mb-2 flex items-center justify-between gap-2">
        <div className="min-w-0">
          <p className="text-xs font-semibold text-primary">选段翻译 · 第 {selection.pageNumber} 页</p>
          <p className="mt-0.5 line-clamp-2 break-words text-[11px] leading-4 text-muted">{selection.selectedText}</p>
        </div>
        <div className="flex shrink-0 items-center gap-1">
          <button type="button" aria-pressed={pinned} aria-label={pinned ? "取消固定译文卡片" : "固定译文卡片"} title={pinned ? "取消固定" : "固定"} onClick={() => setPinned((value) => !value)} className="inline-flex size-8 items-center justify-center rounded-md text-muted hover:bg-chip"><Pin className="size-4" /></button>
          <button type="button" aria-label="关闭译文卡片" onClick={onClose} className="inline-flex size-8 items-center justify-center rounded-md text-muted hover:bg-chip"><X className="size-4" /></button>
        </div>
      </header>
      <div className="mb-2 flex flex-wrap items-center gap-1.5">
        <select
          aria-label="翻译目标语言"
          value={LANGUAGES.includes(controls.targetLanguage as typeof LANGUAGES[number]) ? controls.targetLanguage : "custom"}
          onChange={(event) => {
            const value = event.target.value;
            if (value === "custom") {
              setEditingCustom(true);
              setLanguageDraft(customLanguage || (LANGUAGES.includes(controls.targetLanguage as typeof LANGUAGES[number]) ? "" : controls.targetLanguage));
              return;
            }
            setEditingCustom(false);
            controls.setTargetLanguage(value);
            void controls.translate({ sourceText: selection.selectedText, targetLanguage: value, source: "selection", selection });
          }}
          className="min-h-8 rounded-md border border-line bg-background px-2 text-xs"
        >
          {LANGUAGES.map((language) => <option key={language}>{language}</option>)}
          <option value="custom">自定义语言…</option>
        </select>
        {(editingCustom || !LANGUAGES.includes(controls.targetLanguage as typeof LANGUAGES[number])) && (
          <input aria-label="自定义目标语言" value={editingCustom ? languageDraft : customLanguage || controls.targetLanguage} maxLength={80} onChange={(event) => setLanguageDraft(event.target.value)} placeholder="输入目标语言" className="min-h-8 min-w-0 flex-1 rounded-md border border-line bg-background px-2 text-xs" />
        )}
        {editingCustom && <button type="button" disabled={!languageDraft.trim()} onClick={() => { applyCustomLanguage(); setEditingCustom(false); }} className="min-h-8 rounded-md border border-line px-2 text-xs disabled:opacity-50">应用</button>}
        {failure && <button type="button" onClick={start} className="min-h-8 rounded-md bg-primary px-2.5 text-xs font-medium text-primary-foreground">重试</button>}
        {loading && <button type="button" onClick={controls.cancel} className="min-h-8 rounded-md border border-line px-2.5 text-xs">取消</button>}
        {!loading && !completed && !failure && <button type="button" onClick={start} className="min-h-8 rounded-md bg-primary px-2.5 text-xs font-medium text-primary-foreground">开始翻译</button>}
      </div>
      {loading && <p role="status" className="text-xs text-muted">{controls.status === "streaming" ? "正在生成译文…" : "正在连接 Agent…"}</p>}
      {failure && <p role="alert" className="text-xs text-danger">{controls.error || "翻译失败，请重试"}</p>}
      {current && (completed || loading) && <div className="space-y-2 border-t border-line pt-2">
        <div className="flex items-center justify-between gap-2"><span className="text-[11px] font-medium text-muted">译文 · AI 生成</span>{completed && <button type="button" onClick={() => void navigator.clipboard.writeText(current.translatedText).then(() => setCopyStatus("译文已复制")).catch(() => setCopyStatus("复制失败，请检查浏览器权限"))} className="inline-flex min-h-8 items-center gap-1 rounded px-2 text-xs text-primary"><Copy className="size-3.5" />复制</button>}</div>
        <LatexRenderer content={current.translatedText} aria-label="选段译文" className="text-sm leading-6 text-ink-2" />
        {completed && <button type="button" onClick={() => onExpand(current)} className="min-h-8 rounded-md border border-line px-2.5 text-xs">展开阅读</button>}
        {copyStatus && <p role="status" className="text-xs text-muted">{copyStatus}</p>}
      </div>}
    </div>,
    document.body,
  );
}
