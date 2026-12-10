"use client";

import { useCallback, useLayoutEffect, useRef, useState } from "react";
import { createPortal } from "react-dom";
import { BookmarkPlus, Copy, Pin, X } from "lucide-react";
import { useAuth } from "@/components/auth/auth-provider";
import { LatexRenderer } from "@/components/renderers/latex-renderer";
import type { PaperSelectionContext } from "../paper-agent";
import { paperTranslationCacheKey, paperTranslationMatchesSelection, translationAnnotationInput, type PaperTranslationResult, type TranslationStatus } from "../paper-translation";
import { usePaperAnnotations } from "../annotations/paper-annotations-context";
import { TranslationLanguagePicker } from "./translation-language-picker";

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
  onSaved,
  onClose,
}: {
  selection: PaperSelectionContext;
  controls: PaperTranslationPopoverControls;
  readerRef: { current: HTMLElement | null };
  onExpand: (result: PaperTranslationResult) => void;
  onSaved: () => void;
  onClose: () => void;
}) {
  const cardRef = useRef<HTMLDivElement>(null);
  const [position, setPosition] = useState<{ left: number; top: number } | null>(null);
  const [pinned, setPinned] = useState(false);
  const [copyStatus, setCopyStatus] = useState<string | null>(null);
  const [savingNote, setSavingNote] = useState(false);
  const [saveStatus, setSaveStatus] = useState<string | null>(null);
  const { userId, create } = usePaperAnnotations();
  const { requireAuth } = useAuth();

  const measure = useCallback(() => {
    if (typeof window === "undefined") return;
    const reader = readerRef.current;
    const card = cardRef.current;
    if (!reader || !card) return;
    const bounds = reader.getBoundingClientRect();
    const page = reader.querySelector<HTMLElement>(`[data-pdf-page-number="${selection.pageNumber}"]`);
    const pageRect = page?.getBoundingClientRect();
    const cardRect = card.getBoundingClientRect();
    const gutter = 12;
    const selectionRects = pageRect ? selection.anchor.rects.map((rect) => ({
      left: pageRect.left + rect.x * pageRect.width,
      right: pageRect.left + (rect.x + rect.width) * pageRect.width,
      top: pageRect.top + rect.y * pageRect.height,
      bottom: pageRect.top + (rect.y + rect.height) * pageRect.height,
    })) : [];
    const selectionRight = selectionRects.length ? Math.max(...selectionRects.map((rect) => rect.right)) : bounds.left;
    const selectionLeft = selectionRects.length ? Math.min(...selectionRects.map((rect) => rect.left)) : bounds.left;
    const selectionCenter = selectionRects.length ? (selectionLeft + selectionRight) / 2 : bounds.left + bounds.width / 2;
    const right = selectionRight + gutter;
    const leftSide = selectionLeft - cardRect.width - gutter;
    const hasRight = right + cardRect.width <= bounds.right - gutter;
    const hasLeft = leftSide >= bounds.left + gutter;
    const sideBySide = !pinned && (hasRight || hasLeft);
    const fallbackLeft = selectionCenter > bounds.left + bounds.width / 2
      ? bounds.left + gutter
      : bounds.right - cardRect.width - gutter;
    let left = pinned ? bounds.right - cardRect.width - gutter : hasRight ? right : hasLeft ? leftSide : fallbackLeft;
    let top = pinned ? bounds.top + gutter : sideBySide && selectionRects.length
      ? Math.min(...selectionRects.map((rect) => rect.top))
      : selectionRects.length ? Math.min(...selectionRects.map((rect) => rect.top)) : bounds.top + gutter;
    left = clamp(left, bounds.left + gutter, bounds.right - cardRect.width - gutter);
    top = clamp(top, bounds.top + gutter, bounds.bottom - cardRect.height - gutter);
    if (!pinned && selectionRects.some((rect) => left < rect.right + gutter && left + cardRect.width > rect.left - gutter && top < rect.bottom + gutter && top + cardRect.height > rect.top - gutter)) {
      const below = Math.max(...selectionRects.map((rect) => rect.bottom)) + gutter;
      const above = Math.min(...selectionRects.map((rect) => rect.top)) - cardRect.height - gutter;
      if (below + cardRect.height <= bounds.bottom - gutter) top = below;
      else if (above >= bounds.top + gutter) top = above;
    }
    setPosition({ left, top });
  }, [pinned, readerRef, selection]);

  useLayoutEffect(() => {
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
    const frame = requestAnimationFrame(measure);
    return () => cancelAnimationFrame(frame);
  }, [controls.status, controls.result?.translatedText, selection, measure]);

  if (typeof document === "undefined") return null;
  const cached = controls.getCached(selection.selectedText, controls.targetLanguage, selection);
  const current = paperTranslationMatchesSelection(controls.result, selection, controls.targetLanguage)
    ? controls.result
    : cached;
  const requestKey = JSON.stringify([selection.paperId, paperTranslationCacheKey(selection.selectedText, controls.targetLanguage, selection)]);
  const active = controls.activeKey === requestKey;
  const loading = active && (controls.status === "loading" || controls.status === "streaming");
  const completed = Boolean(current && (cached || (active && controls.status === "completed")));
  const tooLong = selection.selectedText.length > 30_000;
  const failure = active && controls.status === "error";

  const start = () => {
    if (tooLong) return;
    void controls.translate({ sourceText: selection.selectedText, targetLanguage: controls.targetLanguage, source: "selection", selection });
  };
  const selectLanguage = (language: string) => {
    controls.setTargetLanguage(language);
    if (tooLong) return;
    void controls.translate({ sourceText: selection.selectedText, targetLanguage: language, source: "selection", selection });
  };
  const saveAsNote = async () => {
    if (!current || !completed || savingNote) return;
    if (!userId) {
      requireAuth({ notice: "登录后可将译文保存为论文笔记" });
      return;
    }
    setSavingNote(true);
    setSaveStatus(null);
    try {
      await create(translationAnnotationInput(selection, current.translatedText));
      setSaveStatus("译文已保存到笔记");
      onSaved();
    } catch (reason) {
      setSaveStatus(reason instanceof Error ? reason.message : "保存笔记失败");
    } finally {
      setSavingNote(false);
    }
  };

  return createPortal(
    <div
      ref={cardRef}
      role="dialog"
      aria-label="选段译文"
      data-paper-translation-popover="true"
      className="fixed z-[80] flex w-[min(24rem,calc(100vw-24px))] flex-col overflow-hidden rounded-xl border border-line bg-card p-3 text-ink shadow-pop"
      style={{ left: position?.left ?? -10_000, top: position?.top ?? -10_000, maxHeight: "calc(100dvh - 24px)", visibility: position ? "visible" : "hidden" }}
      onKeyDown={(event) => {
        if (event.key === "Escape") {
          event.preventDefault();
          event.stopPropagation();
          onClose();
        }
      }}
    >
      <header className="mb-2 flex shrink-0 items-center justify-between gap-2">
        <div className="min-w-0">
          <p className="text-xs font-semibold text-primary">选段翻译 · 第 {selection.pageNumber} 页</p>
          <p className="mt-0.5 line-clamp-1 break-all text-[11px] leading-4 text-muted">{selection.selectedText}</p>
        </div>
        <div className="flex shrink-0 items-center gap-1">
          <button type="button" aria-pressed={pinned} aria-label={pinned ? "取消固定译文卡片" : "固定译文卡片"} title={pinned ? "取消固定" : "固定"} onClick={() => setPinned((value) => !value)} className="inline-flex size-8 items-center justify-center rounded-md text-muted hover:bg-chip"><Pin className="size-4" /></button>
          <button type="button" aria-label="关闭译文卡片" onClick={onClose} className="inline-flex size-8 items-center justify-center rounded-md text-muted hover:bg-chip"><X className="size-4" /></button>
        </div>
      </header>
      <div className="mb-2 flex shrink-0 flex-wrap items-center gap-1.5">
        <TranslationLanguagePicker value={controls.targetLanguage} onSelect={selectLanguage} />
        {failure && <button type="button" onClick={start} className="min-h-8 rounded-md bg-primary px-2.5 text-xs font-medium text-primary-foreground">重试</button>}
        {loading && <button type="button" onClick={controls.cancel} className="min-h-8 rounded-md border border-line px-2.5 text-xs">取消</button>}
        {!loading && !completed && !failure && <button type="button" disabled={tooLong} onClick={start} className="min-h-8 rounded-md bg-primary px-2.5 text-xs font-medium text-primary-foreground disabled:opacity-50">开始翻译</button>}
      </div>
      {selection.selectedText.length > 6000 && <p className="mb-2 text-[11px] leading-4 text-muted">长选段会拆成多次请求翻译，最多 30,000 字符，按翻译实际接收字符数计费；若中途失败，已完成部分仍可能计费。</p>}
      {tooLong && <p role="alert" className="mb-2 text-xs text-danger">选段超过 30,000 字符，请缩小选区后再翻译。</p>}
      {loading && <p role="status" className="text-xs text-muted">正在翻译…</p>}
      {failure && <p role="alert" className="text-xs text-danger">{controls.error || "翻译失败，请重试"}</p>}
      {current && (completed || loading) && <div className="min-h-0 space-y-2 border-t border-line pt-2">
        <div className="flex items-center justify-between gap-2"><span className="text-[11px] font-medium text-muted">译文</span>{completed && <button type="button" onClick={() => void navigator.clipboard.writeText(current.translatedText).then(() => setCopyStatus("译文已复制")).catch(() => setCopyStatus("复制失败，请检查浏览器权限"))} className="inline-flex min-h-8 items-center gap-1 rounded px-2 text-xs text-primary"><Copy className="size-3.5" />复制</button>}</div>
        <div className="max-h-[min(42vh,24rem)] overflow-y-auto overscroll-contain pr-1">
          <LatexRenderer content={current.translatedText} aria-label="选段译文" className="text-sm leading-6 text-ink-2" />
        </div>
        {completed && <div className="flex flex-wrap gap-2">
          <button type="button" onClick={() => onExpand(current)} className="min-h-8 rounded-md border border-line px-2.5 text-xs">展开阅读</button>
          <button type="button" disabled={savingNote} onClick={() => void saveAsNote()} className="inline-flex min-h-8 items-center gap-1.5 rounded-md border border-line px-2.5 text-xs disabled:opacity-50"><BookmarkPlus className="size-3.5" />{savingNote ? "正在保存…" : "保存为笔记"}</button>
        </div>}
        {copyStatus && <p role="status" className="text-xs text-muted">{copyStatus}</p>}
        {saveStatus && <p role="status" className="text-xs text-muted">{saveStatus}</p>}
      </div>}
    </div>,
    document.body,
  );
}
