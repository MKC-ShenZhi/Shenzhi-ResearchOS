"use client";

import { useCallback, useEffect, useRef, useState } from "react";
import { authClient } from "@/components/auth/auth-client";
import type { AnnotationAnchor, AnnotationColor } from "@/clients/backend/paper-annotations";
import { getSelectionToolbarPosition } from "./anchor";
import { runSelectionSaveOnce } from "./selection-save-lock";
import { useAuth } from "@/components/auth/auth-provider";
import { usePaperAnnotations } from "./paper-annotations-context";
import type { PaperSelectionContext } from "../paper-agent";

export type PdfSelection = { paperId: string; pageNumber: number; selectedText: string; anchor: AnnotationAnchor; documentFingerprint: string | null };
const colors: AnnotationColor[] = ["yellow", "green", "blue", "pink", "purple"];

export function PdfSelectionToolbar({ selection, notice, onClose, onCreated, paperTitle, onAskAI, onTranslate }: {
  selection: PdfSelection | null; notice?: string | null; onClose: () => void; onCreated: (kind: "note" | "highlight") => void;
  paperTitle: string; onAskAI?: (selection: PaperSelectionContext) => void; onTranslate?: (selection: PaperSelectionContext) => void;
}) {
  const { requireAuth, session } = useAuth();
  const { fingerprint, paperId, recentColor, setRecentColor, create } = usePaperAnnotations();
  const [error, setError] = useState<string | null>(null);
  const [isSaving, setIsSaving] = useState(false);
  const saveLockRef = useRef(false);
  const toolbarRef = useRef<HTMLDivElement>(null);
  const [position, setPosition] = useState({ left: 8, top: 8 });
  const updatePosition = useCallback(() => {
    if (!selection) return;
    const toolbar = toolbarRef.current;
    if (!toolbar) return;
    const page = document.querySelector<HTMLElement>(`[data-pdf-page-number="${selection.pageNumber}"]`);
    if (!page?.isConnected) { onClose(); return; }
    const reader = page.closest<HTMLElement>("[data-pdf-reader-root]");
    const pageRect = page.getBoundingClientRect();
    const anchorRect = selection.anchor.rects[0];
    if (reader && anchorRect) {
      const readerRect = reader.getBoundingClientRect();
      const anchorTop = pageRect.top + anchorRect.y * pageRect.height;
      const anchorBottom = pageRect.top + (anchorRect.y + anchorRect.height) * pageRect.height;
      const anchorLeft = pageRect.left + anchorRect.x * pageRect.width;
      const anchorRight = pageRect.left + (anchorRect.x + anchorRect.width) * pageRect.width;
      if (anchorBottom <= readerRect.top || anchorTop >= readerRect.bottom || anchorRight <= readerRect.left || anchorLeft >= readerRect.right) {
        onClose();
        return;
      }
    }
    const rect = toolbar.getBoundingClientRect();
    const next = anchorRect
      ? getSelectionToolbarPosition(anchorRect, pageRect, { width: rect.width, height: rect.height }, { width: window.innerWidth, height: window.innerHeight })
      : null;
    if (!next) { onClose(); return; }
    setPosition((current) => current.left === next.left && current.top === next.top ? current : next);
  }, [selection, onClose]);
  useEffect(() => {
    if (!selection) return;
    const close = (event: KeyboardEvent) => { if (event.key === "Escape") onClose(); };
    const reposition = () => updatePosition();
    window.addEventListener("keydown", close);
    const reader = document.querySelector<HTMLElement>("[data-pdf-reader-root]");
    const page = document.querySelector<HTMLElement>(`[data-pdf-page-number="${selection.pageNumber}"]`);
    reader?.addEventListener("scroll", reposition, { passive: true });
    window.addEventListener("scroll", reposition, true);
    window.addEventListener("resize", reposition);
    const resizeObserver = page ? new ResizeObserver(reposition) : null;
    if (page && resizeObserver) resizeObserver.observe(page);
    const frame = window.requestAnimationFrame(reposition);
    return () => {
      window.cancelAnimationFrame(frame);
      resizeObserver?.disconnect();
      window.removeEventListener("keydown", close);
      reader?.removeEventListener("scroll", reposition);
      window.removeEventListener("scroll", reposition, true);
      window.removeEventListener("resize", reposition);
    };
  }, [selection, onClose, updatePosition]);
  if (!selection) return notice ? <div role="status" className="fixed bottom-4 left-1/2 z-50 -translate-x-1/2 rounded-lg border border-line bg-card px-3 py-2 text-sm text-ink shadow-card">{notice}</div> : null;
  const add = async (kind: "note" | "highlight") => {
    if (saveLockRef.current) return;
    const snapshot = selection;
    const selectedFrame = document.querySelector(`[data-pdf-page-number="${snapshot.pageNumber}"]`);
    const createForAuthenticatedUser = async (authenticatedUserId?: string) => runSelectionSaveOnce(saveLockRef, async () => {
      setIsSaving(true);
      try {
        const current = await authClient.getSession();
        const currentUserId = current.data?.user?.id;
        if (!currentUserId || (authenticatedUserId && currentUserId !== authenticatedUserId) || !selectedFrame?.isConnected || !snapshot.documentFingerprint || (fingerprint && fingerprint !== snapshot.documentFingerprint)) {
          setError("论文或选区已变化，请重新选择原文。");
          return;
        }
        if (paperId !== snapshot.paperId) {
          setError("论文已切换，请重新选择原文。");
          return;
        }
        const input = { page_number: snapshot.pageNumber, kind, selected_text: snapshot.selectedText, note_content: null, color: recentColor, document_fingerprint: snapshot.documentFingerprint, anchor: snapshot.anchor };
        await create(input, currentUserId);
        onCreated(kind);
        onClose();
      } catch (reason) { setError(reason instanceof Error ? reason.message : "保存失败，请重新选择原文。"); }
      finally { setIsSaving(false); }
    });
    if (!session) {
      requireAuth({ notice: "登录后可保存论文标注", onSuccess: async () => { await createForAuthenticatedUser(); } });
      return;
    }
    await createForAuthenticatedUser(session.user.id);
  };
  const selectionContext = (): PaperSelectionContext => ({ paperId: selection.paperId, paperTitle, pageNumber: selection.pageNumber, selectedText: selection.selectedText, anchor: selection.anchor, documentFingerprint: selection.documentFingerprint });
  const choose = (callback?: (context: PaperSelectionContext) => void) => { callback?.(selectionContext()); onClose(); };
  return <div role="toolbar" aria-label="论文选区操作" className="fixed z-50 flex max-w-[calc(100vw-16px)] flex-wrap items-center gap-1 rounded-lg border border-line bg-card p-1 text-xs text-ink shadow-card" ref={toolbarRef} style={{ left: position.left, top: position.top }}>
    {onAskAI && <button type="button" className="rounded px-2 py-1 text-primary hover:bg-primary-soft" onClick={() => choose(onAskAI)}>问 AI</button>}
    {onTranslate && <button type="button" className="rounded px-2 py-1 text-primary hover:bg-primary-soft" onClick={() => choose(onTranslate)}>翻译</button>}
    <button type="button" className="rounded px-2 py-1 hover:bg-chip" disabled={isSaving} onClick={() => void add("highlight")}>{isSaving ? "保存中…" : "高亮"}</button>
    <select disabled={isSaving} aria-label="高亮颜色" value={recentColor} onChange={(event) => setRecentColor(event.target.value as AnnotationColor)}>{colors.map((color) => <option key={color} value={color}>{color}</option>)}</select>
    <button type="button" className="rounded px-2 py-1 hover:bg-chip" disabled={isSaving} onClick={() => void add("note")}>{isSaving ? "保存中…" : "批注"}</button>
    <button type="button" className="rounded px-2 py-1 hover:bg-chip" onClick={() => void navigator.clipboard.writeText(selection.selectedText).then(onClose).catch(() => setError("复制失败，请检查浏览器权限"))}>复制</button>
    <button type="button" aria-label="关闭选区工具条" onClick={onClose}>×</button>
    {notice && <span role="status" className="absolute left-0 top-full rounded bg-card p-2 text-muted shadow-card">{notice}</span>}
    {error && <span role="alert" className="absolute left-0 top-full rounded bg-card p-2 text-danger shadow-card">{error}</span>}
  </div>;
}
