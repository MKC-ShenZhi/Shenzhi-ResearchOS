"use client";

import { useEffect, useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { fetchPaperAnnotationOverlay, paperAnnotationOverlayQueryKey, type AnnotationItem } from "@/clients/backend/paper-annotations";
import { usePaperAnnotations } from "./paper-annotations-context";
import { resolveAnchorInTextLayer } from "./resolve-anchor";
import { HighlightColorPanel } from "./highlight-color-panel";
import { highlightColor } from "./highlight-colors";

export function PdfAnnotationLayer({ pageNumber, frame, textLayerReady, pageWidth, pageHeight, rotation }: { pageNumber: number; frame: HTMLElement | null; textLayerReady: number; pageWidth: number; pageHeight: number; rotation: number }) {
  const { userId, paperId, fingerprint, targetItem, hoveredItemId, setHoveredItemId, update, remove, setRecentColor } = usePaperAnnotations();
  const [active, setActive] = useState<AnnotationItem | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  useEffect(() => {
    if (!active) return;
    const closeOutside = (event: PointerEvent) => { if (!(event.target as Element).closest?.("[data-highlight-editor]")) setActive(null); };
    const closeEscape = (event: KeyboardEvent) => { if (event.key === "Escape") setActive(null); };
    document.addEventListener("pointerdown", closeOutside);
    document.addEventListener("keydown", closeEscape);
    return () => { document.removeEventListener("pointerdown", closeOutside); document.removeEventListener("keydown", closeEscape); };
  }, [active]);
  const query = useQuery({
    queryKey: paperAnnotationOverlayQueryKey(userId ?? "", paperId, pageNumber),
    queryFn: () => fetchPaperAnnotationOverlay(userId!, paperId, pageNumber),
    enabled: Boolean(userId),
  });
  const [resolved, setResolved] = useState<Record<number, AnnotationItem["anchor"]["rects"]>>({});
  const safe = (item: AnnotationItem) => Boolean(fingerprint && item.document_fingerprint === fingerprint) &&
    item.anchor.rotation === rotation && Math.abs(item.anchor.pageWidth - pageWidth) < 1 && Math.abs(item.anchor.pageHeight - pageHeight) < 1;
  const items = (query.data?.items ?? []).filter(safe);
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
  const visible = [...items.map((item) => ({ item, rects: item.anchor.rects })), ...outdated.filter((item) => resolved[item.id]).map((item) => ({ item, rects: resolved[item.id] }))];
  const activeRects = visible.find(({ item }) => item.id === active?.id)?.rects;
  const activeRect = activeRects?.[0];
  const change = async (color?: AnnotationItem["color"]) => {
    if (!active || busy) return;
    setBusy(true); setError(null);
    try { if (color) { await update(active, { color }); setRecentColor(color); } else await remove(active); setActive(null); }
    catch (reason) { setError(reason instanceof Error ? reason.message : "标注更新失败"); }
    finally { setBusy(false); }
  };
  return <>
    <div className="pointer-events-none absolute inset-0 z-[3]">
      {visible.flatMap(({ item, rects }) => rects.map((rect, index) => {
        const emphasized = item.id === targetItem?.id || item.id === hoveredItemId || item.id === active?.id;
        return <button type="button" title="编辑高亮" aria-label={`编辑第 ${pageNumber} 页高亮`} key={`${item.id}-${index}`} onClick={(event) => { event.stopPropagation(); if (item.kind === "highlight") setActive(item); }} onMouseEnter={() => setHoveredItemId(item.id)} onMouseLeave={() => setHoveredItemId(null)} className={`pointer-events-auto absolute cursor-pointer rounded-[2px] mix-blend-multiply transition-[filter,box-shadow] duration-150 ${emphasized ? "z-10 ring-1 ring-primary/60 brightness-95" : ""}`} style={{ left: `${rect.x * 100}%`, top: `${rect.y * 100}%`, width: `${rect.width * 100}%`, height: `${rect.height * 100}%`, background: highlightColor(item.color).overlay }} />;
      }))}
      {active && activeRect && <div data-highlight-editor className="pointer-events-auto absolute z-20" style={{ left: `${Math.min(activeRect.x * 100, 70)}%`, top: `${Math.min((activeRect.y + activeRect.height) * 100 + 1, 80)}%` }}><HighlightColorPanel current={active.color} disabled={busy} onChoose={(color) => void change(color)} onClear={() => void change()} />{error && <p role="alert" className="rounded bg-card p-2 text-xs text-danger">{error}</p>}</div>}
    </div>
    {outdated.some((item) => !resolved[item.id]) && <span className="sr-only">PDF 版本已变化，部分标注位置待确认；可在笔记中查看原文。</span>}
  </>;
}
