"use client";

import { useEffect, useMemo, useRef, useState } from "react";
import { createPortal } from "react-dom";
import { useQuery } from "@tanstack/react-query";
import { MessageSquareText, X } from "lucide-react";
import { fetchPaperAnnotationOverlay, paperAnnotationOverlayQueryKey, type AnnotationItem } from "@/clients/backend/paper-annotations";
import { usePaperAnnotations } from "./paper-annotations-context";
import { resolveAnchorInTextLayer } from "./resolve-anchor";
import { HighlightColorPanel } from "./highlight-color-panel";
import { highlightColor } from "./highlight-colors";

export function PdfAnnotationLayer({ pageNumber, frame, textLayerReady, pageWidth, pageHeight, rotation }: { pageNumber: number; frame: HTMLElement | null; textLayerReady: number; pageWidth: number; pageHeight: number; rotation: number }) {
  const { userId, paperId, fingerprint, targetItem, hoveredItemId, update, remove, setRecentColor } = usePaperAnnotations();
  const [active, setActive] = useState<AnnotationItem | null>(null);
  const [editorPosition, setEditorPosition] = useState({ left: 8, top: 8 });
  const editorRef = useRef<HTMLDivElement>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  useEffect(() => {
    if (!active) return;
    const closeOutside = (event: PointerEvent) => { if (!editorRef.current?.contains(event.target as Node) && !frame?.contains(event.target as Node)) setActive(null); };
    const closeEscape = (event: KeyboardEvent) => { if (event.key === "Escape") setActive(null); };
    document.addEventListener("pointerdown", closeOutside);
    document.addEventListener("keydown", closeEscape);
    return () => { document.removeEventListener("pointerdown", closeOutside); document.removeEventListener("keydown", closeEscape); };
  }, [active, frame]);
  const query = useQuery({
    queryKey: paperAnnotationOverlayQueryKey(userId ?? "", paperId, pageNumber),
    queryFn: () => fetchPaperAnnotationOverlay(userId!, paperId, pageNumber),
    enabled: Boolean(userId),
  });
  const [resolved, setResolved] = useState<Record<number, AnnotationItem["anchor"]["rects"]>>({});
  const safe = (item: AnnotationItem) => Boolean(fingerprint && item.document_fingerprint === fingerprint) &&
    item.anchor.rotation === rotation && Math.abs(item.anchor.pageWidth - pageWidth) < 1 && Math.abs(item.anchor.pageHeight - pageHeight) < 1;
  const outdated = (query.data?.items ?? []).filter((item) => !safe(item));
  useEffect(() => {
    if (!frame || outdated.length === 0) return;
    const layer = frame.querySelector<HTMLElement>(".textLayer");
    if (!layer) return;
    const next: typeof resolved = {};
    for (const item of outdated) {
      const rects = resolveAnchorInTextLayer(item, layer, frame);
      if (rects) next[item.id] = rects;
    }
    const timer = window.setTimeout(() => setResolved(next), 0);
    return () => window.clearTimeout(timer);
  // The text layer is rendered asynchronously by PDF.js after the page frame mounts.
  // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [frame, fingerprint, query.data, pageWidth, pageHeight, rotation, textLayerReady]);
  const visible = useMemo(() => {
    const records = query.data?.items ?? [];
    const matches = (item: AnnotationItem) => Boolean(fingerprint && item.document_fingerprint === fingerprint) &&
      item.anchor.rotation === rotation && Math.abs(item.anchor.pageWidth - pageWidth) < 1 && Math.abs(item.anchor.pageHeight - pageHeight) < 1;
    return records.flatMap((item) => {
      const rects = matches(item) ? item.anchor.rects : resolved[item.id];
      return rects ? [{ item, rects }] : [];
    });
  }, [query.data, fingerprint, rotation, pageWidth, pageHeight, resolved]);
  const activeRects = visible.find(({ item }) => item.id === active?.id)?.rects;
  const activeRect = activeRects?.[0];
  useEffect(() => {
    if (!frame) return;
    const onClick = (event: MouseEvent) => {
      if (window.getSelection()?.toString().trim()) return;
      const bounds = frame.getBoundingClientRect();
      const x = (event.clientX - bounds.left) / bounds.width;
      const y = (event.clientY - bounds.top) / bounds.height;
      const hit = [...visible].reverse().find(({ rects }) => rects.some((rect) => x >= rect.x && x <= rect.x + rect.width && y >= rect.y && y <= rect.y + rect.height));
      if (hit) { setActive(hit.item); setError(null); } else setActive(null);
    };
    frame.addEventListener("click", onClick);
    return () => frame.removeEventListener("click", onClick);
  }, [frame, visible]);
  useEffect(() => {
    if (!frame || !activeRect) return;
    const place = () => {
      const bounds = frame.getBoundingClientRect();
      const x = bounds.left + activeRect.x * bounds.width;
      const y = bounds.top + (activeRect.y + activeRect.height) * bounds.height;
      if (active?.kind === "note") {
        const reader = frame.closest<HTMLElement>("[data-pdf-reader-root]")?.getBoundingClientRect();
        const rightEdge = reader?.right ?? window.innerWidth;
        const leftEdge = reader?.left ?? 0;
        const selectionRight = x + activeRect.width * bounds.width;
        const panelWidth = Math.min(280, Math.max(180, rightEdge - leftEdge - 16));
        const left = selectionRight + 12 + panelWidth <= rightEdge ? selectionRight + 12
          : x - panelWidth - 12 >= leftEdge ? x - panelWidth - 12
            : Math.max(leftEdge + 8, rightEdge - panelWidth - 8);
        setEditorPosition({ left, top: Math.max(8, Math.min(y - 12, window.innerHeight - 190)) });
      } else {
        setEditorPosition({ left: Math.max(8, Math.min(x, window.innerWidth - 200)), top: y + 78 <= window.innerHeight ? y + 8 : Math.max(8, y - activeRect.height * bounds.height - 78) });
      }
    };
    place();
    window.addEventListener("resize", place);
    window.addEventListener("scroll", place, true);
    return () => { window.removeEventListener("resize", place); window.removeEventListener("scroll", place, true); };
  }, [frame, activeRect, active?.kind]);
  const change = async (color?: AnnotationItem["color"]) => {
    if (!active || busy) return;
    setBusy(true); setError(null);
    try { if (color) { await update(active, { color }); setRecentColor(color); } else await remove(active); setActive(null); }
    catch (reason) { setError(reason instanceof Error ? reason.message : "标注更新失败"); }
    finally { setBusy(false); }
  };
  return <>
    <div aria-hidden="true" className="pointer-events-none absolute inset-0 z-[3]">
      {visible.flatMap(({ item, rects }) => rects.map((rect, index) => {
        const emphasized = item.id === targetItem?.id || item.id === hoveredItemId || item.id === active?.id;
        return <span key={`${item.id}-${index}`} className={`absolute rounded-[2px] mix-blend-multiply transition-[filter,box-shadow] duration-150 ${emphasized ? "z-10 ring-1 ring-primary/60 brightness-95" : ""}`} style={{ left: `${rect.x * 100}%`, top: `${rect.y * 100}%`, width: `${rect.width * 100}%`, height: `${rect.height * 100}%`, background: highlightColor(item.color).overlay }} />;
      }))}
    </div>
    <div className="pointer-events-none absolute inset-0 z-[4]">
      {visible.filter(({ item }) => item.kind === "note").map(({ item, rects }) => {
        const rect = rects[0];
        if (!rect) return null;
        return <button key={item.id} type="button" title="查看批注" aria-label={`查看第 ${pageNumber} 页批注${item.note_content?.trim() ? `：${item.note_content.slice(0, 80)}` : ""}`} aria-expanded={active?.id === item.id} onClick={(event) => { event.stopPropagation(); setActive(item); setError(null); }} className="pointer-events-auto absolute flex size-6 items-center justify-center rounded-md border border-black/20 text-ink shadow-sm hover:brightness-95 focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-primary" style={{ left: `max(3px, calc(${rect.x * 100}% - 29px))`, top: `${rect.y * 100}%`, backgroundColor: highlightColor(item.color).swatch }}><MessageSquareText aria-hidden="true" className="size-4" /></button>;
      })}
    </div>
    {active && activeRect && createPortal(<div ref={editorRef} data-highlight-editor className="fixed z-[100]" style={editorPosition}>{active.kind === "note" ? <section aria-label="原文旁的批注" className="w-[min(280px,calc(100vw-16px))] max-h-44 overflow-y-auto rounded-xl border border-line bg-card p-3 text-sm text-ink shadow-lg"><div className="mb-2 flex items-center justify-between gap-2 text-xs font-medium text-muted"><span>我的批注 · 第 {pageNumber} 页</span><button type="button" aria-label="关闭批注" onClick={() => setActive(null)} className="rounded p-1 hover:bg-chip focus-visible:outline-2 focus-visible:outline-primary"><X aria-hidden="true" className="size-4" /></button></div><p className="whitespace-pre-wrap break-words leading-6">{active.note_content || "暂无批注内容"}</p></section> : <><HighlightColorPanel current={active.color} disabled={busy} onChoose={(color) => void change(color)} onClear={() => void change()} />{error && <p role="alert" className="rounded bg-card p-2 text-xs text-danger">{error}</p>}</>}</div>, document.body)}
    {outdated.some((item) => !resolved[item.id]) && <span className="sr-only">PDF 版本已变化，部分标注位置待确认；可在笔记中查看原文。</span>}
  </>;
}
