"use client";

import { memo, useCallback, useEffect, useLayoutEffect, useMemo, useRef, useState, type RefObject } from "react";
import { Document, Page, pdfjs } from "react-pdf";
import "react-pdf/dist/Page/TextLayer.css";
import { cn } from "@/lib/utils";
import { normalizeSelectionRects, selectionContext } from "../annotations/anchor";
import { highlightColor } from "../annotations/highlight-colors";
import { PdfAnnotationLayer } from "../annotations/pdf-annotation-layer";
import { PdfSelectionToolbar, type PdfSelection } from "../annotations/pdf-selection-toolbar";
import { usePaperAnnotations } from "../annotations/paper-annotations-context";
import type { AnnotationItem } from "@/clients/backend/paper-annotations";
import type { PaperSelectionContext } from "../paper-agent";
import {
  INITIAL_PAGE_COUNT,
  initialRenderedPageCount,
  isFinalPageVisible,
  nextRenderedPageCount,
  renderedPageCountForTarget,
} from "./pdf-pagination";
pdfjs.GlobalWorkerOptions.workerSrc = new URL(
  "pdfjs-dist/build/pdf.worker.min.mjs",
  import.meta.url,
).toString();

type ScrollAnchor = { frame: HTMLElement; fractionX: number; fractionY: number };

/** 视口中心所在的页面及其相对位置，缩放后据此恢复滚动位置。 */
function readScrollAnchor(root: HTMLElement): ScrollAnchor | null {
  const rootRect = root.getBoundingClientRect();
  const centerX = rootRect.left + root.clientWidth / 2;
  const centerY = rootRect.top + root.clientHeight / 2;
  const frames = root.querySelectorAll<HTMLElement>("[data-pdf-frame]");
  for (const frame of frames) {
    const rect = frame.getBoundingClientRect();
    if (rect.bottom < centerY) continue;
    return {
      frame,
      fractionX: rect.width ? (centerX - rect.left) / rect.width : 0.5,
      fractionY: rect.height ? Math.max(0, (centerY - rect.top) / rect.height) : 0,
    };
  }
  return null;
}

/**
 * react-pdf 在缩放变化时会以新的 key 重新挂载画布，新画布在渲染完成前为空白。
 * 页面框按页面比例固定尺寸，避免布局塌陷；宽度变化时把旧画布内容复制到覆盖层上，
 * 拉伸显示直到新画布渲染完成，使缩放过程保持连续。
 */
const PdfPageFrame = memo(function PdfPageFrame({
  pageNumber,
  width,
  scrollRootRef,
  inputRef,
  onRenderSuccess,
  onTextLayerReady,
  translationSelection,
  onOpenNote,
}: {
  pageNumber: number;
  width: number;
  scrollRootRef: RefObject<HTMLElement | null>;
  inputRef?: RefObject<HTMLDivElement | null>;
  onRenderSuccess: (pageNumber: number) => void;
  onTextLayerReady: (pageNumber: number) => void;
  translationSelection: PaperSelectionContext | null;
  onOpenNote?: (item: AnnotationItem) => void;
}) {
  const [aspectRatio, setAspectRatio] = useState<number | null>(null);
  const frameRef = useRef<HTMLDivElement>(null);
  const [frameElement, setFrameElement] = useState<HTMLDivElement | null>(null);
  const attachFrame = useCallback((node: HTMLDivElement | null) => { frameRef.current = node; setFrameElement(node); }, []);
  const snapshotRef = useRef<HTMLCanvasElement>(null);
  const liveCanvasRef = useRef<HTMLCanvasElement | null>(null);
  const renderedCanvasRef = useRef<HTMLCanvasElement | null>(null);
  const renderedWidthRef = useRef<number | null>(null);
  const [dimensions, setDimensions] = useState({ width: 0, height: 0, rotation: 0 });
  const [textLayerReady, setTextLayerReady] = useState(0);
  const [isNearViewport, setIsNearViewport] = useState(pageNumber === 1);

  useEffect(() => {
    const frame = frameRef.current;
    const root = scrollRootRef.current;
    if (!frame || !root) return;
    const observer = new IntersectionObserver(([entry]) => {
      setIsNearViewport(Boolean(entry?.isIntersecting));
    }, { root, rootMargin: "1200px 0px" });
    observer.observe(frame);
    return () => observer.disconnect();
  }, [scrollRootRef]);

  useEffect(() => {
    if (isNearViewport) return;
    renderedCanvasRef.current = null;
    liveCanvasRef.current = null;
    renderedWidthRef.current = null;
    const snapshot = snapshotRef.current;
    if (snapshot) {
      snapshot.hidden = true;
      snapshot.width = 0;
      snapshot.height = 0;
    }
  }, [isNearViewport]);

  // 布局副作用先于 react-pdf 清理旧画布的副作用执行，此时旧画布的像素仍然完整。
  useLayoutEffect(() => {
    const snapshot = snapshotRef.current;
    const source = renderedCanvasRef.current;
    const frame = frameRef.current;
    const root = scrollRootRef.current;
    if (!snapshot || !source || !frame || !root) return;
    if (renderedWidthRef.current === null || renderedWidthRef.current === width) return;
    if (!snapshot.hidden || source.width === 0 || source.height === 0) return;

    // 只为视口附近的页面保留快照，避免长论文缩放时复制所有页面。
    const rootRect = root.getBoundingClientRect();
    const rect = frame.getBoundingClientRect();
    if (rect.bottom < rootRect.top - root.clientHeight || rect.top > rootRect.bottom + root.clientHeight) return;

    snapshot.width = source.width;
    snapshot.height = source.height;
    snapshot.getContext("2d")?.drawImage(source, 0, 0);
    snapshot.hidden = false;
  }, [scrollRootRef, width]);

  const attachCanvas = useCallback((canvas: HTMLCanvasElement | null) => { liveCanvasRef.current = canvas; }, []);
  const handleTextLayerReady = useCallback(() => {
    setTextLayerReady((value) => value + 1);
    onTextLayerReady(pageNumber);
  }, [onTextLayerReady, pageNumber]);

  const handleRenderSuccess = useCallback(() => {
    renderedCanvasRef.current = liveCanvasRef.current;
    renderedWidthRef.current = width;
    const snapshot = snapshotRef.current;
    if (snapshot && !snapshot.hidden) {
      snapshot.hidden = true;
      snapshot.width = 0;
      snapshot.height = 0;
    }
    onRenderSuccess(pageNumber);
  }, [onRenderSuccess, pageNumber, width]);
  const handlePageLoadSuccess = useCallback((page: { getViewport: (options: { scale: number }) => { width: number; height: number; rotation: number }; width: number; height: number }) => {
    const viewport = page.getViewport({ scale: 1 });
    setDimensions({ width: viewport.width, height: viewport.height, rotation: viewport.rotation });
    if (page.width > 0) setAspectRatio(page.height / page.width);
  }, []);

  return (
    <div
      ref={attachFrame}
      data-pdf-frame
      data-pdf-page-number={pageNumber}
      className="pdf-viewer-frame"
      style={{ width, height: Math.floor(width * (aspectRatio ?? 1.414)) }}
      data-pdf-page-width={dimensions.width}
      data-pdf-page-height={dimensions.height}
      data-pdf-rotation={dimensions.rotation}
    >
      {isNearViewport && <Page
        pageNumber={pageNumber}
        width={width}
        devicePixelRatio={Math.min(window.devicePixelRatio || 1, 2)}
        className="pdf-viewer-page isolate"
        inputRef={inputRef}
        canvasRef={attachCanvas}
        renderTextLayer={true}
        renderAnnotationLayer={false}
        onLoadSuccess={handlePageLoadSuccess}
        onRenderSuccess={handleRenderSuccess}
        onRenderTextLayerSuccess={handleTextLayerReady}
      />}
      <canvas ref={snapshotRef} hidden aria-hidden="true" className="pdf-viewer-snapshot" />
      {translationSelection?.pageNumber === pageNumber && translationSelection.anchor.rects.map((rect, index) => (
        <span key={index} aria-hidden="true" className="pointer-events-none absolute z-[3] border-b-[3px] border-primary" style={{ left: `${rect.x * 100}%`, top: `${rect.y * 100}%`, width: `${rect.width * 100}%`, height: `${rect.height * 100}%` }} />
      ))}
      {isNearViewport && dimensions.width > 0 && <PdfAnnotationLayer pageNumber={pageNumber} frame={frameElement} textLayerReady={textLayerReady} pageWidth={dimensions.width} pageHeight={dimensions.height} rotation={dimensions.rotation} onOpenNote={onOpenNote} />}
    </div>
  );
});

export function PdfDocumentView({
  file,
  width,
  numPages,
  scrollRootRef,
  onLoadSuccess,
  onLoadError,
  onFirstPageReady,
  onReachedEnd,
  className,
  onAnnotationCreated,
  paperTitle,
  onAskAI,
  onTranslate,
  targetSelection,
  translationSelection,
  onSelectionLocated,
  onOpenNote,
}: {
  file: string;
  width: number;
  numPages: number | null;
  scrollRootRef: RefObject<HTMLElement | null>;
  onLoadSuccess: (value: { numPages: number; fingerprints: (string | null)[] }) => void;
  onLoadError: (error: Error) => void;
  onFirstPageReady: () => void;
  onReachedEnd?: () => void;
  className?: string;
  onAnnotationCreated?: (kind: "note" | "highlight") => void;
  paperTitle: string;
  onAskAI?: (selection: PaperSelectionContext) => void;
  onTranslate?: (selection: PaperSelectionContext) => void;
  targetSelection: PaperSelectionContext | null;
  translationSelection: PaperSelectionContext | null;
  onSelectionLocated: () => void;
  onOpenNote?: (item: AnnotationItem) => void;
}) {
  const [renderCount, setRenderCount] = useState(() => (
    initialRenderedPageCount(numPages ?? INITIAL_PAGE_COUNT)
  ));
  const [selection, setSelection] = useState<PdfSelection | null>(null);
  const [selectionNotice, setSelectionNotice] = useState<string | null>(null);
  const readyPagesRef = useRef(new Map<number, number>());
  const [locationRevision, setLocationRevision] = useState(0);
  const locationRequestRef = useRef<{ id: string; page: number } | null>(null);
  const handleTextPageReady = useCallback((page: number) => {
    readyPagesRef.current.set(page, (readyPagesRef.current.get(page) ?? 0) + 1);
    if (locationRequestRef.current && page === locationRequestRef.current.page) {
      setLocationRevision((revision) => revision + 1);
    }
  }, []);
  const { paperId, setFingerprint, targetItem, clearLocation } = usePaperAnnotations();
  const sentinelRef = useRef<HTMLDivElement>(null);
  const firstReadyFileRef = useRef<string | null>(null);
  const fingerprintRef = useRef<string | null>(null);
  const lastPageRef = useRef<HTMLDivElement>(null);
  const lastReadyRef = useRef(false);
  const reachedEndRef = useRef(false);
  const scrollAnchorRef = useRef<ScrollAnchor | null>(null);
  const visiblePageCount = Math.min(numPages ?? 0, renderCount);
  const pageNumbers = Array.from({ length: visiblePageCount }, (_, index) => index + 1);

  useEffect(() => {
    const root = scrollRootRef.current;
    if (!root) return;
    const textLayerFor = (node: Node | null): HTMLElement | null => {
      const element = node instanceof Element ? node : node?.parentElement;
      return element?.closest<HTMLElement>(".textLayer") ?? null;
    };
    const readSelection = () => {
      const selection = window.getSelection();
      if (!selection || selection.isCollapsed || selection.rangeCount !== 1) return;
      const range = selection.getRangeAt(0);
      const start = textLayerFor(range.startContainer);
      const end = textLayerFor(range.endContainer);
      if (!start || !root.contains(start)) return;
      if (start !== end) { setSelection(null); setSelectionNotice("目前一次只能选择同一页中的文字"); return; }
      const frame = start.closest<HTMLElement>("[data-pdf-frame]");
      const selectedText = selection.toString().trim();
      const pageNumber = Number(frame?.dataset.pdfPageNumber);
      const pageWidth = Number(frame?.dataset.pdfPageWidth);
      const pageHeight = Number(frame?.dataset.pdfPageHeight);
      const rotation = Number(frame?.dataset.pdfRotation) as 0 | 90 | 180 | 270;
      if (!frame || !selectedText || !pageNumber || !pageWidth || !pageHeight) return;
      if (selectedText.length > 20_000) { setSelection(null); setSelectionNotice("所选文字过长，请缩小选区后重试"); return; }
      const rawRects = Array.from(range.getClientRects());
      if (rawRects.length > 100) { setSelection(null); setSelectionNotice("选区跨越内容过多，请缩小选区后重试"); return; }
      const rects = normalizeSelectionRects(rawRects, frame.getBoundingClientRect());
      if (!rects.length) return;
      setSelectionNotice(null);
      const before = document.createRange();
      before.selectNodeContents(start);
      before.setEnd(range.startContainer, range.startOffset);
      const context = selectionContext(start.textContent ?? "", selectedText, before.toString().length);
      setSelection({ paperId, pageNumber, selectedText, documentFingerprint: fingerprintRef.current, anchor: { version: 1, ...context, pageWidth, pageHeight, rotation, rects } });
    };
    const onPointerUp = (event: PointerEvent) => window.requestAnimationFrame(() => {
        if (event.target instanceof Element && event.target.closest('[data-paper-selection-toolbar], [data-highlight-color-panel], [data-highlight-editor]')) return;
        const current = window.getSelection();
        if (current && !current.isCollapsed) { readSelection(); return; }
        const target = event.target instanceof Element ? event.target : null;
        const frame = target?.closest<HTMLElement>("[data-pdf-frame]");
        if (frame && !frame.querySelector(".textLayer span")) {
          setSelection(null);
          setSelectionNotice("此页没有可选文本，可能是扫描版 PDF；当前不支持 OCR。");
          return;
        }
        if (root.contains(target)) {
          setSelection(null);
          setSelectionNotice(null);
        }
    });
    const onKeyUp = (event: KeyboardEvent) => {
      if (event.key === "Shift" || event.shiftKey) readSelection();
    };
    document.addEventListener("pointerup", onPointerUp);
    document.addEventListener("keyup", onKeyUp);
    return () => {
      document.removeEventListener("pointerup", onPointerUp);
      document.removeEventListener("keyup", onKeyUp);
    };
  }, [scrollRootRef, paperId]);

  const locationRequest = useMemo(() => targetSelection
    ? { kind: "selection" as const, page: targetSelection.pageNumber, anchor: targetSelection.anchor, fingerprint: targetSelection.documentFingerprint, id: `${targetSelection.paperId}:${targetSelection.pageNumber}:${targetSelection.selectedText.slice(0, 40)}` }
    : targetItem ? { kind: "annotation" as const, page: targetItem.page_number, anchor: targetItem.anchor, fingerprint: targetItem.document_fingerprint, color: targetItem.kind === "highlight" ? targetItem.color : null, id: `annotation:${targetItem.id}:${targetItem.version}` }
      : null, [targetSelection, targetItem]);
  useEffect(() => {
    const request = locationRequest;
    locationRequestRef.current = request ? { id: request.id, page: request.page } : null;
    if (!request) return;
    if (numPages === null) return;
    if (request.page < 1 || request.page > numPages) {
      if (request.kind === "annotation") clearLocation();
      else onSelectionLocated();
      return;
    }
    const root = scrollRootRef.current;
    if (!root) return;
    if (request.page > visiblePageCount) {
      const frame = window.requestAnimationFrame(() => {
        if (locationRequestRef.current?.id === request.id) {
          setRenderCount((current) => renderedPageCountForTarget(current, request.page, numPages));
        }
      });
      return () => window.cancelAnimationFrame(frame);
    }
    const frame = root.querySelector<HTMLElement>(`[data-pdf-page-number="${request.page}"]`);
    if (!frame) return;
    if (!readyPagesRef.current.has(request.page) || !frame.querySelector(".textLayer")) {
      root.scrollTop += frame.getBoundingClientRect().top - root.getBoundingClientRect().top;
      return;
    }
    const animation = window.requestAnimationFrame(() => {
      if (locationRequestRef.current?.id !== request.id || !frame.isConnected || !root.isConnected) return;
      const currentFingerprint = fingerprintRef.current;
      if (request.fingerprint && currentFingerprint && request.fingerprint !== currentFingerprint) {
        setSelectionNotice("论文文件已变化，请从当前 PDF 重新定位或选择原文。");
        if (request.kind === "annotation") clearLocation();
        else onSelectionLocated();
        return;
      }
      const rect = request.anchor.rects[0];
      if (!rect) return;
      const frameBounds = frame.getBoundingClientRect();
      const rootBounds = root.getBoundingClientRect();
      const targetTop = frameBounds.top + rect.y * frameBounds.height;
      const targetLeft = frameBounds.left + rect.x * frameBounds.width;
      root.scrollTop += targetTop - rootBounds.top - root.clientHeight / 3;
      if (targetLeft < rootBounds.left || targetLeft > rootBounds.right) {
        root.scrollLeft += targetLeft - rootBounds.left - root.clientWidth / 3;
      }
      const locationColor = request.kind === "annotation" && request.color
        ? highlightColor(request.color).overlay
        : "rgb(255 214 102 / 0.28)";
      const reducedMotion = window.matchMedia("(prefers-reduced-motion: reduce)").matches;
      for (const selectionRect of request.anchor.rects) {
        const marker = document.createElement("span");
        marker.setAttribute("aria-hidden", "true");
        marker.className = "pointer-events-none absolute z-[4] rounded-[2px] mix-blend-multiply";
        Object.assign(marker.style, {
          left: `${selectionRect.x * 100}%`, top: `${selectionRect.y * 100}%`,
          width: `${selectionRect.width * 100}%`, height: `${selectionRect.height * 100}%`,
          backgroundColor: locationColor,
        });
        frame.appendChild(marker);
        if (reducedMotion) {
          window.setTimeout(() => marker.remove(), 1200);
        } else {
          const animation = marker.animate([
            { opacity: 0, offset: 0 }, { opacity: 1, offset: 0.08 },
            { opacity: 1, offset: 0.65 }, { opacity: 0, offset: 1 },
          ], { duration: 1700, easing: "ease-out", fill: "forwards" });
          animation.onfinish = () => marker.remove();
        }
      }
      if (request.kind === "annotation") clearLocation();
      else onSelectionLocated();
    });
    return () => window.cancelAnimationFrame(animation);
  }, [locationRequest, locationRevision, numPages, visiblePageCount, scrollRootRef, clearLocation, onSelectionLocated]);

  useEffect(() => {
    readyPagesRef.current.clear();
    fingerprintRef.current = null;
    lastReadyRef.current = false;
    reachedEndRef.current = false;
  }, [file]);

  const checkReachedEnd = useCallback(() => {
    const root = scrollRootRef.current;
    const lastPage = lastPageRef.current;
    if (!root || !lastPage || !lastReadyRef.current || reachedEndRef.current) return;
    if (!isFinalPageVisible(lastPage.getBoundingClientRect(), root.getBoundingClientRect())) return;
    reachedEndRef.current = true;
    onReachedEnd?.();
  }, [onReachedEnd, scrollRootRef]);

  const handlePageRenderSuccess = useCallback((pageNumber: number) => {
    if (pageNumber === 1 && firstReadyFileRef.current !== file) {
      firstReadyFileRef.current = file;
      const root = scrollRootRef.current;
      if (root) scrollAnchorRef.current = readScrollAnchor(root);
      onFirstPageReady();
    }
    if (pageNumber === numPages) {
      lastReadyRef.current = true;
      checkReachedEnd();
    }
  }, [file, numPages, onFirstPageReady, scrollRootRef, checkReachedEnd]);

  useEffect(() => {
    const root = scrollRootRef.current;
    if (!root) return;
    root.addEventListener("scroll", checkReachedEnd);
    return () => root.removeEventListener("scroll", checkReachedEnd);
  }, [checkReachedEnd, scrollRootRef]);

  useEffect(() => {
    const root = scrollRootRef.current;
    if (!root) return;
    let frame = 0;
    const recordAnchor = () => {
      cancelAnimationFrame(frame);
      frame = requestAnimationFrame(() => {
        scrollAnchorRef.current = readScrollAnchor(root);
      });
    };
    root.addEventListener("scroll", recordAnchor, { passive: true });
    return () => {
      cancelAnimationFrame(frame);
      root.removeEventListener("scroll", recordAnchor);
    };
  }, [scrollRootRef]);

  // 宽度变化后把缩放前视口中心的位置重新对准视口中心。
  useLayoutEffect(() => {
    const root = scrollRootRef.current;
    const anchor = scrollAnchorRef.current;
    if (!root || !anchor?.frame.isConnected) return;
    const rootRect = root.getBoundingClientRect();
    const rect = anchor.frame.getBoundingClientRect();
    root.scrollTop += rect.top + anchor.fractionY * rect.height - (rootRect.top + root.clientHeight / 2);
    root.scrollLeft += rect.left + anchor.fractionX * rect.width - (rootRect.left + root.clientWidth / 2);
  }, [scrollRootRef, width]);

  useEffect(() => {
    const sentinel = sentinelRef.current;
    if (!sentinel || !numPages || renderCount >= numPages) return;

    const observer = new IntersectionObserver(([entry]) => {
      if (!entry?.isIntersecting) return;
      setRenderCount((current) => nextRenderedPageCount(current, numPages));
    }, {
      root: scrollRootRef.current,
      rootMargin: "1000px 0px",
    });
    observer.observe(sentinel);
    return () => observer.disconnect();
  }, [numPages, renderCount, scrollRootRef]);

  return (
    <>
      <style>{`
        .pdf-viewer-frame {
          position: relative;
          flex: none;
          overflow: hidden;
          background: #fff;
          border-radius: 2px;
          box-shadow: 0 0 0 1px rgb(0 0 0 / 0.04), var(--shadow-pop);
        }

        .pdf-viewer-page {
          position: relative;
        }

        .pdf-viewer-snapshot {
          position: absolute;
          inset: 0;
          z-index: 2;
          width: 100%;
          height: 100%;
          pointer-events: none;
        }

        .pdf-viewer-page .textLayer {
          z-index: 1;
          pointer-events: auto;
          user-select: text;
          -webkit-user-select: text;
        }

        .pdf-viewer-page .textLayer span,
        .pdf-viewer-page .textLayer br {
          color: transparent !important;
          text-shadow: none !important;
        }


        .pdf-viewer-page .textLayer { pointer-events: auto; user-select: text; -webkit-user-select: text; }

        .pdf-viewer-page .textLayer ::selection {
          background: rgb(96 165 250 / 0.22);
        }
      `}</style>
      <Document
        file={file}
        className={cn("flex min-w-full flex-col gap-6", className)}
        onLoadSuccess={useCallback((document: { fingerprints: (string | null)[]; numPages: number }) => {
          fingerprintRef.current = document.fingerprints[0] ?? null;
          setFingerprint(fingerprintRef.current);
          onLoadSuccess({ numPages: document.numPages, fingerprints: document.fingerprints });
        }, [onLoadSuccess, setFingerprint])}
        onLoadError={onLoadError}
        loading={null}
        error={null}
      >
        {pageNumbers.map((pageNumber) => (
          <PdfPageFrame
            key={pageNumber}
            pageNumber={pageNumber}
            width={width}
            scrollRootRef={scrollRootRef}
            inputRef={pageNumber === numPages ? lastPageRef : undefined}
            onRenderSuccess={handlePageRenderSuccess}
            onTextLayerReady={handleTextPageReady}
            translationSelection={translationSelection}
            onOpenNote={onOpenNote}
          />
        ))}
        {numPages !== null && renderCount < numPages && (
          <div ref={sentinelRef} aria-hidden="true" className="h-px w-full" />
        )}
      </Document>
      <PdfSelectionToolbar notice={selectionNotice} selection={selection} paperTitle={paperTitle} onAskAI={onAskAI} onTranslate={onTranslate} onClose={() => { setSelection(null); setSelectionNotice(null); window.getSelection()?.removeAllRanges(); }} onCreated={(kind) => onAnnotationCreated?.(kind)} />
    </>
  );
}
