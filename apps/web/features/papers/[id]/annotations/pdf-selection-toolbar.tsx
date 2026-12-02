"use client";

import { useEffect, useState } from "react";
import { useQueryClient } from "@tanstack/react-query";
import { createPaperAnnotation } from "@/clients/backend/paper-annotations";
import { authClient } from "@/components/auth/auth-client";
import type { AnnotationAnchor, AnnotationColor } from "@/clients/backend/paper-annotations";
import { useAuth } from "@/components/auth/auth-provider";
import { usePaperAnnotations } from "./paper-annotations-context";
import type { PaperSelectionContext } from "../paper-agent";

export type PdfSelection = { pageNumber: number; selectedText: string; anchor: AnnotationAnchor; left: number; top: number };
const colors: AnnotationColor[] = ["yellow", "green", "blue", "pink", "purple"];

export function PdfSelectionToolbar({ selection, onClose, onCreated, paperTitle, onAskAI, onTranslate }: {
  selection: PdfSelection | null; onClose: () => void; onCreated: (kind: "note" | "highlight") => void;
  paperTitle: string; onAskAI?: (selection: PaperSelectionContext) => void; onTranslate?: (selection: PaperSelectionContext) => void;
}) {
  const { requireAuth } = useAuth();
  const { fingerprint, paperId, recentColor, setRecentColor, create } = usePaperAnnotations();
  const cache = useQueryClient();
  const [error, setError] = useState<string | null>(null);
  useEffect(() => {
    if (!selection) return;
    const close = (event: KeyboardEvent) => { if (event.key === "Escape") onClose(); };
    const closeOnMove = () => onClose();
    const closeOutside = (event: PointerEvent) => {
      if (!(event.target instanceof Element) || !event.target.closest('[role="toolbar"][aria-label="论文选区操作"]')) onClose();
    };
    window.addEventListener("keydown", close);
    window.addEventListener("resize", closeOnMove);
    window.addEventListener("scroll", closeOnMove, true);
    window.visualViewport?.addEventListener("resize", closeOnMove);
    window.visualViewport?.addEventListener("scroll", closeOnMove);
    window.addEventListener("pointerdown", closeOutside);
    return () => {
      window.removeEventListener("keydown", close);
      window.removeEventListener("resize", closeOnMove);
      window.removeEventListener("scroll", closeOnMove, true);
      window.visualViewport?.removeEventListener("resize", closeOnMove);
      window.visualViewport?.removeEventListener("scroll", closeOnMove);
      window.removeEventListener("pointerdown", closeOutside);
    };
  }, [selection, onClose]);
  if (!selection) return null;
  const add = async (kind: "note" | "highlight") => {
    const snapshot = selection;
    const selectedFrame = document.querySelector(`[data-pdf-page-number="${snapshot.pageNumber}"]`);
    const input = { page_number: snapshot.pageNumber, kind, selected_text: snapshot.selectedText, note_content: null, color: recentColor, document_fingerprint: fingerprint, anchor: snapshot.anchor };
    if (!requireAuth({ notice: "登录后可保存论文标注", onSuccess: async () => {
      const current = await authClient.getSession();
      const userId = current.data?.user?.id;
      if (!userId || !selectedFrame?.isConnected || !fingerprint) { setError("论文或选区已变化，请重新选择原文。"); return; }
      try {
        await createPaperAnnotation(userId, paperId, input);
        await cache.invalidateQueries({ queryKey: ["paper-annotations", userId, paperId] });
        await cache.invalidateQueries({ queryKey: ["paper-annotation-overlay", userId, paperId, snapshot.pageNumber] });
        onCreated(kind);
        onClose();
      } catch (reason) { setError(reason instanceof Error ? reason.message : "保存失败，请重新选择原文。"); }
    } })) return;
    try {
      await create(input);
      onCreated(kind);
      onClose();
    } catch (reason) { setError(reason instanceof Error ? reason.message : "保存失败，请重试"); }
  };
  const selectionContext = (): PaperSelectionContext => ({ paperId, paperTitle, pageNumber: selection.pageNumber, selectedText: selection.selectedText, anchor: selection.anchor, documentFingerprint: fingerprint });
  const choose = (callback?: (context: PaperSelectionContext) => void) => { callback?.(selectionContext()); onClose(); };
  return <div role="toolbar" aria-label="论文选区操作" className="fixed z-50 flex max-w-[calc(100vw-16px)] flex-wrap items-center gap-1 rounded-lg border border-line bg-card p-1 text-xs text-ink shadow-card" style={{ left: Math.max(8, Math.min(window.innerWidth - 300, selection.left)), top: Math.max(8, selection.top - 48) }} onPointerDown={(event) => event.preventDefault()}>
    {onAskAI && <button type="button" className="rounded px-2 py-1 text-primary hover:bg-primary-soft" onClick={() => choose(onAskAI)}>问 AI</button>}
    {onTranslate && <button type="button" className="rounded px-2 py-1 text-primary hover:bg-primary-soft" onClick={() => choose(onTranslate)}>翻译</button>}
    <button type="button" className="rounded px-2 py-1 hover:bg-chip" onClick={() => void add("highlight")}>高亮</button>
    <select aria-label="高亮颜色" value={recentColor} onChange={(event) => setRecentColor(event.target.value as AnnotationColor)}>{colors.map((color) => <option key={color} value={color}>{color}</option>)}</select>
    <button type="button" className="rounded px-2 py-1 hover:bg-chip" onClick={() => void add("note")}>批注</button>
    <button type="button" className="rounded px-2 py-1 hover:bg-chip" onClick={() => void navigator.clipboard.writeText(selection.selectedText).then(onClose).catch(() => setError("复制失败，请检查浏览器权限"))}>复制</button>
    <button type="button" aria-label="关闭选区工具条" onClick={onClose}>×</button>
    {error && <span role="alert" className="absolute left-0 top-full rounded bg-card p-2 text-danger shadow-card">{error}</span>}
  </div>;
}
