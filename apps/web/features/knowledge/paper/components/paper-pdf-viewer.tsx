"use client";

import dynamic from "next/dynamic";
import { useCallback, useEffect, useRef, useState, type Dispatch, type ReactNode, type SetStateAction } from "react";
import {
  ExternalLink,
  FileText,
  Loader2,
} from "lucide-react";
import { Button } from "@/components/ui/button";
import { apiPath } from "@/clients/backend/http";
import { cn } from "@/lib/utils";
import { paperExternalUrl } from "@/lib/navigation/paper";
import type { PaperSelectionContext } from "../paper-agent";
import { PaperTranslationPopover } from "./paper-translation-popover";
import type { PaperTranslationPopoverControls } from "./paper-translation-popover";
import type { PaperTranslationResult } from "../paper-translation";
import type { AnnotationItem } from "@/clients/backend/paper-annotations";

const PdfDocumentView = dynamic(
  () => import("./pdf-document-view").then((module) => module.PdfDocumentView),
  { ssr: false },
);

export type ViewerState =
  | "loading"
  | "rendering"
  | "ready"
  | "unavailable"
  | "no_pdf";

function ExternalSourceLink({ href }: { href: string }) {
  return (
    <a
      href={href}
      target="_blank"
      rel="noreferrer"
      className="inline-flex items-center gap-1 text-primary hover:underline"
    >
      在新窗口打开 PDF <ExternalLink className="size-3" />
    </a>
  );
}

function StatePanel({
  children,
  icon = <FileText className="size-8 text-faint" />,
}: {
  children: ReactNode;
  icon?: ReactNode;
}) {
  return (
    <div className="mx-4 my-4 flex min-h-96 flex-1 flex-col items-center justify-center gap-3 rounded-xl border border-line/70 bg-card/80 p-8 text-center text-sm text-muted">
      {icon}
      {children}
    </div>
  );
}

export function PaperPdfViewer({
  paperId,
  pdfUrl,
  title,
  zoom,
  setZoom,
  onViewerStateChange,
  onReachedEnd,
  onAnnotationCreated,
  onAskAISelection,
  onTranslateSelection,
  targetSelection,
  onSelectionLocated,
  translationSelection,
  translation,
  onExpandTranslation,
  onTranslationSaved,
  onOpenNote,
  onCloseTranslation,
}: {
  paperId: string;
  pdfUrl: string | null;
  title: string;
  zoom: number;
  setZoom: Dispatch<SetStateAction<number>>;
  onViewerStateChange: (state: ViewerState) => void;
  onReachedEnd?: () => void;
  onAnnotationCreated?: (kind: "note" | "highlight") => void;
  onAskAISelection?: (selection: PaperSelectionContext) => void;
  onTranslateSelection?: (selection: PaperSelectionContext) => void;
  targetSelection: PaperSelectionContext | null;
  onSelectionLocated: () => void;
  translationSelection: PaperSelectionContext | null;
  translation: PaperTranslationPopoverControls;
  onExpandTranslation: (result: PaperTranslationResult) => void;
  onTranslationSaved: () => void;
  onOpenNote: (item: AnnotationItem) => void;
  onCloseTranslation: () => void;
}) {
  const externalUrl = paperExternalUrl(pdfUrl);
  const [state, setState] = useState<ViewerState>(() => {
    if (!pdfUrl) return "no_pdf";
    return "loading";
  });
  const [numPages, setNumPages] = useState<number | null>(null);
  const [contentWidth, setContentWidth] = useState(0);
  const [retryKey, setRetryKey] = useState(0);
  const contentRef = useRef<HTMLDivElement>(null);
  const readerRef = useRef<HTMLElement>(null);
  const pdfPath = apiPath(
    `/paper-resource/pdf?paperId=${encodeURIComponent(paperId)}`,
  );
  const updateState = useCallback((nextState: ViewerState) => {
    setState(nextState);
    onViewerStateChange(nextState);
  }, [onViewerStateChange]);

  useEffect(() => {
    const element = contentRef.current;
    if (!element || (state !== "loading" && state !== "rendering" && state !== "ready")) return;

    const updateWidth = () => {
      const nextWidth = element.clientWidth;
      if (nextWidth > 0) setContentWidth(nextWidth);
    };
    updateWidth();
    const observer = new ResizeObserver(updateWidth);
    observer.observe(element);
    return () => observer.disconnect();
  }, [state]);

  useEffect(() => {
    // Reset the local reader state when the displayed paper changes.
    // eslint-disable-next-line react-hooks/set-state-in-effect
    setNumPages(null);
    setZoom(1);
    updateState(!pdfUrl ? "no_pdf" : "loading");
  }, [paperId, pdfUrl, retryKey, setZoom, updateState]);

  const fittedWidth = Math.max(280, contentWidth - 32);
  const pageWidth = Math.round(fittedWidth * zoom);
  const isViewerState = state === "loading" || state === "rendering" || state === "ready";
  const showViewer = Boolean(pdfUrl) && isViewerState;

  useEffect(() => {
    const element = contentRef.current;
    if (!element || !showViewer) return;

    const handleWheel = (event: WheelEvent) => {
      if (!event.ctrlKey && !event.metaKey) return;
      event.preventDefault();
      setZoom((current) => Math.min(
        2.5,
        Math.max(0.75, Number((current - Math.sign(event.deltaY) * 0.1).toFixed(2))),
      ));
    };

    element.addEventListener("wheel", handleWheel, { passive: false });
    return () => element.removeEventListener("wheel", handleWheel);
  }, [setZoom, showViewer]);

  const handleDocumentLoad = useCallback(({ numPages: loadedPages }: { numPages: number }) => {
    setNumPages(loadedPages);
    updateState("rendering");
  }, [updateState]);

  const handleFirstPageReady = useCallback(() => {
    updateState("ready");
  }, [updateState]);

  const handleDocumentError = useCallback((error: Error) => {
    const status = (error as Error & { status?: unknown }).status;
    if (status === 404) {
      updateState("no_pdf");
    } else {
      updateState("unavailable");
    }
  }, [updateState]);

  return (
    <section
      ref={readerRef}
      aria-label={`${title} PDF 阅读区`}
      className="flex h-full min-h-0 flex-col overflow-hidden bg-chip/60"
    >
      {showViewer && (
        <div
          ref={contentRef}
          data-pdf-reader-root
          className="relative min-h-0 flex-1 overflow-auto p-4"
        >
          {(state === "loading" || state === "rendering") && (
            <div className="pointer-events-none absolute inset-x-0 top-4 z-10 flex justify-center">
              <span role="status" className="inline-flex items-center gap-2 rounded-lg border border-line bg-card px-3 py-2 text-xs text-muted shadow-card">
                <Loader2 className="size-3.5 animate-spin" /> {state === "loading" ? "正在加载论文 PDF..." : "正在渲染论文 PDF..."}
              </span>
            </div>
          )}
          {contentWidth > 0 && (
            <PdfDocumentView
              key={`${paperId}-${retryKey}-${pdfPath}`}
              file={pdfPath}
              numPages={numPages}
              width={pageWidth}
              scrollRootRef={contentRef}
              className={cn(zoom > 1 ? "items-start" : "items-center")}
              onLoadSuccess={handleDocumentLoad}
              onLoadError={handleDocumentError}
              onFirstPageReady={handleFirstPageReady}
              onReachedEnd={onReachedEnd}
              onAnnotationCreated={onAnnotationCreated}
              paperTitle={title}
              onAskAI={onAskAISelection}
              onTranslate={onTranslateSelection}
              targetSelection={targetSelection}
              translationSelection={translationSelection}
              onSelectionLocated={onSelectionLocated}
              onOpenNote={onOpenNote}
            />
          )}
        </div>
      )}

      {state === "unavailable" && (
        <StatePanel>
          <p>当前论文暂无法在线加载 PDF</p>
          <Button variant="outline" size="sm" onClick={() => setRetryKey((current) => current + 1)}>
            重试
          </Button>
          {externalUrl && <ExternalSourceLink href={externalUrl} />}
        </StatePanel>
      )}

      {state === "no_pdf" && (
        <StatePanel>
          <p>当前论文暂无可用 PDF 链接</p>
          <p className="px-5 text-xs">可继续阅读摘要与元信息，或通过 DOI 访问论文主页。</p>
        </StatePanel>
      )}
      {translationSelection && <PaperTranslationPopover
        selection={translationSelection}
        controls={translation}
        readerRef={readerRef}
        onExpand={onExpandTranslation}
        onSaved={onTranslationSaved}
        onClose={onCloseTranslation}
      />}
    </section>
  );
}
