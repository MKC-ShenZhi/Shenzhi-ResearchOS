"use client";

import { useCallback, useEffect, useLayoutEffect, useRef, useState, type RefObject } from "react";
import { Document, Page, pdfjs } from "react-pdf";
import "react-pdf/dist/Page/TextLayer.css";
import { cn } from "@/lib/utils";
import { normalizeSelectionRects, selectionContext } from "../annotations/anchor";
import { PdfAnnotationLayer } from "../annotations/pdf-annotation-layer";
import { PdfSelectionToolbar, type PdfSelection } from "../annotations/pdf-selection-toolbar";
import { usePaperAnnotations } from "../annotations/paper-annotations-context";
import type { PaperSelectionContext } from "../paper-agent";
import {
  INITIAL_PAGE_COUNT,
  initialRenderedPageCount,
  isFinalPageVisible,
  nextRenderedPageCount,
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
function PdfPageFrame({
  pageNumber,
  width,
  scrollRootRef,
  inputRef,
  onRenderSuccess,
  onTextLayerReady,
}: {
  pageNumber: number;
  width: number;
  scrollRootRef: RefObject<HTMLElement | null>;
  inputRef?: RefObject<HTMLDivElement | null>;
  onRenderSuccess: () => void;
  onTextLayerReady: (pageNumber: number) => void;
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

  const handleRenderSuccess = () => {
    renderedCanvasRef.current = liveCanvasRef.current;
    renderedWidthRef.current = width;
    const snapshot = snapshotRef.current;
    if (snapshot && !snapshot.hidden) {
      snapshot.hidden = true;
      // 释放快照占用的位图内存。
      snapshot.width = 0;
      snapshot.height = 0;
    }
    onRenderSuccess();
  };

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
        canvasRef={(canvas) => {
          if (canvas) liveCanvasRef.current = canvas;
        }}
        renderTextLayer={true}
        renderAnnotationLayer={false}
        onLoadSuccess={(page) => {
          const viewport = page.getViewport({ scale: 1 });
          setDimensions({ width: viewport.width, height: viewport.height, rotation: viewport.rotation });
          if (page.width > 0) setAspectRatio(page.height / page.width);
        }}
        onRenderSuccess={handleRenderSuccess}
        onRenderTextLayerSuccess={() => { setTextLayerReady((value) => value + 1); onTextLayerReady(pageNumber); }}
      />}
      <canvas ref={snapshotRef} hidden aria-hidden="true" className="pdf-viewer-snapshot" />
      {isNearViewport && dimensions.width > 0 && <PdfAnnotationLayer pageNumber={pageNumber} frame={frameElement} textLayerReady={textLayerReady} pageWidth={dimensions.width} pageHeight={dimensions.height} rotation={dimensions.rotation} />}
    </div>
  );
}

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
  onSelectionLocated,
}: {
  file: string;
  width: number;
  numPages: number | null;
  scrollRootRef: RefObject<HTMLElement | null>;
  onLoadSuccess: (value: { numPages: number; fingerprints: (string | null)[] }) => void;
  onLoadError: (error: Error) => void;
  onFirstPageReady: () => void;
  onReachedEnd: () => void;
  className?: string;
  onAnnotationCreated?: (kind: "note" | "highlight") => void;
  paperTitle: string;
  onAskAI?: (selection: PaperSelectionContext) => void;
  onTranslate?: (selection: PaperSelectionContext) => void;
  targetSelection: PaperSelectionContext | null;
  onSelectionLocated: () => void;
}) {
  const [renderCount, setRenderCount] = useState(() => (
    initialRenderedPageCount(numPages ?? INITIAL_PAGE_COUNT)
  ));
  const [selection, setSelection] = useState<PdfSelection | null>(null);
  const [readyTextPages, setReadyTextPages] = useState<Record<number, number>>({});
  const { setFingerprint, targetItem, clearLocation } = usePaperAnnotations();
  const targetPage = targetItem?.page_number ?? null;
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
      if (!start || start !== end || !root.contains(start)) return;
      const frame = start.closest<HTMLElement>("[data-pdf-frame]");
      const selectedText = selection.toString().trim();
      const pageNumber = Number(frame?.dataset.pdfPageNumber);
      const pageWidth = Number(frame?.dataset.pdfPageWidth);
      const pageHeight = Number(frame?.dataset.pdfPageHeight);
      const rotation = Number(frame?.dataset.pdfRotation) as 0 | 90 | 180 | 270;
      if (!frame || !selectedText || !pageNumber || !pageWidth || !pageHeight) return;
      const rects = normalizeSelectionRects(Array.from(range.getClientRects()), frame.getBoundingClientRect());
      if (!rects.length) return;
      const before = document.createRange();
      before.selectNodeContents(start);
      before.setEnd(range.startContainer, range.startOffset);
      const context = selectionContext(start.textContent ?? "", selectedText, before.toString().length);
      const location = range.getBoundingClientRect();
      setSelection({ pageNumber, selectedText, anchor: { version: 1, ...context, pageWidth, pageHeight, rotation, rects }, left: location.left, top: location.top });
    };
    const onPointerUp = () => readSelection();
    const onKeyUp = (event: KeyboardEvent) => {
      if (event.key === "Shift" || event.shiftKey) readSelection();
    };
    document.addEventListener("pointerup", onPointerUp);
    document.addEventListener("keyup", onKeyUp);
    return () => {
      document.removeEventListener("pointerup", onPointerUp);
      document.removeEventListener("keyup", onKeyUp);
    };
  }, [scrollRootRef]);

  useEffect(() => {
    if (!targetPage || !numPages || targetPage > numPages) return;
    const timer = window.setTimeout(() => setRenderCount((current) => Math.max(current, targetPage)), 0);
    return () => window.clearTimeout(timer);
  }, [targetPage, numPages]);

  useEffect(() => {
    const page = targetSelection?.pageNumber;
    if (!page || !numPages || page > numPages) return;
    const timer = window.setTimeout(() => setRenderCount((current) => Math.max(current, page)), 0);
    return () => window.clearTimeout(timer);
  }, [targetSelection, numPages]);

  useEffect(() => {
    const page = targetSelection?.pageNumber;
    if (!targetSelection || !page || !readyTextPages[page] || page > visiblePageCount) return;
    const root = scrollRootRef.current;
    const frame = Array.from(root?.querySelectorAll<HTMLElement>("[data-pdf-page-number]") ?? []).find((node) => node.dataset.pdfPageNumber === String(page));
    if (!root || !frame || !frame.querySelector(".textLayer")) return;
    const animation = window.requestAnimationFrame(() => {
      frame.scrollIntoView({ block: "start", behavior: "smooth" });
      const rect = targetSelection.anchor.rects[0];
      if (rect && targetSelection.documentFingerprint === fingerprintRef.current) root.scrollBy({ top: rect.y * frame.clientHeight - root.clientHeight / 3, behavior: "smooth" });
      frame.classList.add("outline", "outline-2", "outline-primary");
      window.setTimeout(() => frame.classList.remove("outline", "outline-2", "outline-primary"), 1800);
      onSelectionLocated();
    });
    return () => window.cancelAnimationFrame(animation);
  }, [targetSelection, readyTextPages, visiblePageCount, scrollRootRef, onSelectionLocated]);

  useEffect(() => {
    if (!targetPage || targetPage > visiblePageCount || !readyTextPages[targetPage]) return;
    const root = scrollRootRef.current;
    const frame = Array.from(root?.querySelectorAll<HTMLElement>("[data-pdf-page-number]") ?? []).find((node) => node.dataset.pdfPageNumber === String(targetPage));
    if (!root || !frame || !frame.querySelector(".textLayer")) return;
    const animation = window.requestAnimationFrame(() => {
      const rect = targetItem?.anchor.rects[0];
      const matches = Boolean(targetItem?.document_fingerprint && targetItem.document_fingerprint === fingerprintRef.current);
      frame.scrollIntoView({ block: "start", behavior: "smooth" });
      if (rect && matches) root.scrollBy({ top: rect.y * frame.clientHeight - root.clientHeight / 3, behavior: "smooth" });
      frame.classList.add("outline", "outline-2", "outline-primary");
      window.setTimeout(() => frame.classList.remove("outline", "outline-2", "outline-primary"), 1800);
      clearLocation();
    });
    return () => window.cancelAnimationFrame(animation);
  }, [targetPage, targetItem, visiblePageCount, readyTextPages, scrollRootRef, clearLocation]);

  const handleFirstPageReady = useCallback(() => {
    if (firstReadyFileRef.current === file) return;
    firstReadyFileRef.current = file;
    const root = scrollRootRef.current;
    if (root) scrollAnchorRef.current = readScrollAnchor(root);
    onFirstPageReady();
  }, [file, onFirstPageReady, scrollRootRef]);

  useEffect(() => {
    lastReadyRef.current = false;
    reachedEndRef.current = false;
    const timer = window.setTimeout(() => { setSelection(null); setReadyTextPages({}); setFingerprint(null); }, 0);
    return () => window.clearTimeout(timer);
  }, [file, setFingerprint]);

  const checkReachedEnd = useCallback(() => {
    const root = scrollRootRef.current;
    const lastPage = lastPageRef.current;
    if (!root || !lastPage || !lastReadyRef.current || reachedEndRef.current) return;
    if (!isFinalPageVisible(lastPage.getBoundingClientRect(), root.getBoundingClientRect())) return;
    reachedEndRef.current = true;
    onReachedEnd();
  }, [onReachedEnd, scrollRootRef]);

  const handleLastPageReady = useCallback(() => {
    lastReadyRef.current = true;
    checkReachedEnd();
  }, [checkReachedEnd]);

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
        }

        .pdf-viewer-page .textLayer span,
        .pdf-viewer-page .textLayer br {
          color: transparent !important;
          text-shadow: none !important;
        }

        .pdf-viewer-page .textLayer ::selection {
          background: rgb(96 165 250 / 0.22);
        }
      `}</style>
      <Document
        file={file}
        className={cn("flex min-w-full flex-col gap-6", className)}
        onLoadSuccess={(document) => { fingerprintRef.current = document.fingerprints[0] ?? null; setFingerprint(fingerprintRef.current); onLoadSuccess({ numPages: document.numPages, fingerprints: document.fingerprints }); }}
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
            onRenderSuccess={() => {
              if (pageNumber === 1) handleFirstPageReady();
              if (pageNumber === numPages) handleLastPageReady();
            }}
            onTextLayerReady={(page) => setReadyTextPages((current) => ({ ...current, [page]: (current[page] ?? 0) + 1 }))}
          />
        ))}
        {numPages !== null && renderCount < numPages && (
          <div ref={sentinelRef} aria-hidden="true" className="h-px w-full" />
        )}
      </Document>
      <PdfSelectionToolbar selection={selection} paperTitle={paperTitle} onAskAI={onAskAI} onTranslate={onTranslate} onClose={() => { setSelection(null); window.getSelection()?.removeAllRanges(); }} onCreated={(kind) => onAnnotationCreated?.(kind)} />
    </>
  );
}
