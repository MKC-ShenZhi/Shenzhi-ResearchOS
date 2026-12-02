"use client";

import { useEffect, useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { fetchPaperAnnotationOverlay, paperAnnotationOverlayQueryKey, type AnnotationItem } from "@/clients/backend/paper-annotations";
import { usePaperAnnotations } from "./paper-annotations-context";
import { resolveAnchorInTextLayer } from "./resolve-anchor";

const COLORS = { yellow: "rgb(250 204 21 / 0.30)", green: "rgb(74 222 128 / 0.28)", blue: "rgb(96 165 250 / 0.28)", pink: "rgb(244 114 182 / 0.28)", purple: "rgb(192 132 252 / 0.28)" };

export function PdfAnnotationLayer({ pageNumber, frame, textLayerReady, pageWidth, pageHeight, rotation }: { pageNumber: number; frame: HTMLElement | null; textLayerReady: number; pageWidth: number; pageHeight: number; rotation: number }) {
  const { userId, paperId, fingerprint, targetItem, hoveredItemId } = usePaperAnnotations();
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
  return <>
    <div aria-hidden="true" className="pointer-events-none absolute inset-0 z-[3]">
      {visible.flatMap(({ item, rects }) => rects.map((rect, index) => {
        const emphasized = item.id === targetItem?.id || item.id === hoveredItemId;
        return <span key={`${item.id}-${index}`} className={`absolute rounded-[2px] transition-[filter,box-shadow] duration-150 ${emphasized ? "z-10 ring-2 ring-primary/70 brightness-95" : ""}`} style={{ left: `${rect.x * 100}%`, top: `${rect.y * 100}%`, width: `${rect.width * 100}%`, height: `${rect.height * 100}%`, background: COLORS[item.color] }} />;
      }))}
    </div>
    {outdated.some((item) => !resolved[item.id]) && <span className="sr-only">PDF 版本已变化，部分标注位置待确认；可在笔记中查看原文。</span>}
  </>;
}
