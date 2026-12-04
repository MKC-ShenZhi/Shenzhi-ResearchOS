"use client";

import {
  useCallback,
  useEffect,
  useRef,
  useState,
  type CSSProperties,
  type KeyboardEvent,
} from "react";
import { PanelRightOpen, Quote } from "lucide-react";
import { useQueryClient } from "@tanstack/react-query";
import { apiJson } from "@/clients/backend/http";
import { recordPaperBehavior } from "@/clients/backend/behavior";
import { paperReadStatusQueryKey, publishPaperRead } from "@/clients/backend/read-status";
import { KnowledgeClientError } from "@/clients/knowledge";
import { useAuth } from "@/components/auth/auth-provider";
import { Tabs, TabsList, TabsTrigger } from "@/components/ui/tabs";
import { CollectionPicker } from "@/features/knowledge/papers/components/collection-picker";
import { PaperEngagementCounts } from "@/features/knowledge/interactions/components/paper-engagement-counts";
import { PaperLikeButton } from "@/features/knowledge/interactions/components/paper-like-button";
import { useKnowledgePaper } from "@/features/knowledge/paper/use-knowledge-paper";
import { KnowledgePaperSkeleton } from "@/features/knowledge/paper/components/paper-skeleton";
import { normalizeInternalReturnTo } from "@/lib/navigation/internal-return-to";
import { PaperBackButton, PaperTopbar } from "./components/paper-topbar";
import { PaperAbstractView } from "./components/paper-abstract-view";
import { PaperPdfViewer, type ViewerState } from "./components/paper-pdf-viewer";
import { PaperRightPanel } from "./components/right-panel";
import { PaperShareButton } from "./components/paper-share-button";
import { useVisualViewport } from "@/hooks/use-visual-viewport";
import { ActiveReadTracker } from "../active-read-tracker";
import { PaperAnnotationsProvider, usePaperAnnotations } from "./annotations/paper-annotations-context";
import type { PaperSelectionContext } from "./paper-agent";
import type { AnnotationItem } from "@/clients/backend/paper-annotations";
import { paperTranslationCacheKey, type PaperTranslationResult, type TranslationMode } from "./paper-translation";
import { usePaperTranslation } from "./use-paper-translation";
import { formatCitationText } from "./paper-citation";

type PaperViewMode = "abstract" | "paper";

const DEFAULT_ASSISTANT_WIDTH_PERCENT = 30;
const MIN_READER_WIDTH = 420;
const MIN_ASSISTANT_WIDTH = 320;
const RESIZER_WIDTH = 12;
const LAYOUT_INLINE_PADDING = 12;
const ABSTRACT_TRANSLATION_LANGUAGE = "中文（简体）";

function clampAssistantWidthPercent(percent: number, availableWidth: number) {
  const minPercent = (MIN_ASSISTANT_WIDTH / availableWidth) * 100;
  const maxPercent = Math.min(
    58,
    ((availableWidth - MIN_READER_WIDTH) / availableWidth) * 100,
  );
  return Math.min(maxPercent, Math.max(minPercent, percent));
}

export function PaperDetailPage({ paperId, returnTo }: { paperId: string; returnTo?: string | null }) {
  const { session } = useAuth();
  return <PaperAnnotationsProvider userId={session?.user?.id ?? null} paperId={paperId}>
    <PaperDetailContent paperId={paperId} returnTo={returnTo} />
  </PaperAnnotationsProvider>;
}

function PaperDetailContent({ paperId, returnTo }: { paperId: string; returnTo?: string | null }) {
  const { requestLocation } = usePaperAnnotations();
  const { data: paper, isPending, isError, error, refetch } = useKnowledgePaper(paperId);
  const { session, isPending: isIdentityPending } = useAuth();
  const userId = session?.user?.id ?? null;
  const translation = usePaperTranslation(paperId, userId);
  const cancelTranslation = translation.cancel;
  const queryClient = useQueryClient();
  const safeReturnTo = normalizeInternalReturnTo(returnTo);
  const [viewMode, setViewMode] = useState<PaperViewMode>("abstract");
  const [hasOpenedPaper, setHasOpenedPaper] = useState(false);
  const [assistantCollapsed, setAssistantCollapsed] = useState(false);
  const [focusReading, setFocusReading] = useState(false);
  const [assistantWidthPercent, setAssistantWidthPercent] = useState(DEFAULT_ASSISTANT_WIDTH_PERCENT);
  const [isResizing, setIsResizing] = useState(false);
  const layoutRef = useRef<HTMLDivElement>(null);
  const activeReadTrackerRef = useRef<ActiveReadTracker | null>(null);
  activeReadTrackerRef.current ??= new ActiveReadTracker();
  const [zoom, setZoom] = useState(1);
  const [viewerState, setViewerState] = useState<ViewerState>("loading");
  const [mobilePanel, setMobilePanel] = useState<"reader" | "assistant">("reader");
  const mobilePanelBeforeFocusRef = useRef<"reader" | "assistant">("reader");
  const [rightPanelTab, setRightPanelTab] = useState("info");
  const [translationMode, setTranslationMode] = useState<TranslationMode>("original");
  const [selectionForQuestion, setSelectionForQuestion] = useState<PaperSelectionContext | null>(null);
  const [translationSelection, setTranslationSelection] = useState<PaperSelectionContext | null>(null);
  const [selectionToLocate, setSelectionToLocate] = useState<PaperSelectionContext | null>(null);
  const [annotationFocus, setAnnotationFocus] = useState<{ id: number; token: number } | null>(null);
  const [expandedTranslation, setExpandedTranslation] = useState<PaperTranslationResult | null>(null);
  const expandedTranslationUiRef = useRef<{ rightPanelTab: string; mobilePanel: "reader" | "assistant"; focusReading: boolean }>({ rightPanelTab: "info", mobilePanel: "reader", focusReading: false });
  const activePaperIdRef = useRef(paperId);
  const activeTranslationUserRef = useRef(userId);
  const [citationFeedback, setCitationFeedback] = useState<{ message: string; error: boolean } | null>(null);
  const [focusAudioToken, setFocusAudioToken] = useState(0);
  const viewportRef = useVisualViewport<HTMLDivElement>();

  const resizeAssistant = (clientX: number) => {
    const bounds = layoutRef.current?.getBoundingClientRect();
    if (!bounds) return;

    const availableWidth =
      bounds.width - 2 * LAYOUT_INLINE_PADDING - RESIZER_WIDTH;
    if (availableWidth <= 0) return;

    const assistantWidth =
      bounds.right -
      LAYOUT_INLINE_PADDING -
      clientX -
      RESIZER_WIDTH / 2;
    setAssistantWidthPercent(
      clampAssistantWidthPercent((assistantWidth / availableWidth) * 100, availableWidth),
    );
  };

  const handleResizeKeyDown = (event: KeyboardEvent<HTMLDivElement>) => {
    if (event.key !== "ArrowLeft" && event.key !== "ArrowRight") return;
    event.preventDefault();
    const bounds = layoutRef.current?.getBoundingClientRect();
    if (!bounds) return;
    const availableWidth =
      bounds.width - 2 * LAYOUT_INLINE_PADDING - RESIZER_WIDTH;
    if (availableWidth <= 0) return;
    const change = event.key === "ArrowRight" ? -2 : 2;
    setAssistantWidthPercent(
      clampAssistantWidthPercent(assistantWidthPercent + change, availableWidth),
    );
  };

  const handleViewModeChange = (nextMode: string) => {
    if (nextMode !== "abstract" && nextMode !== "paper") return;
    setViewMode(nextMode);
    if (nextMode === "paper") {
      setHasOpenedPaper(true);
      if (window.innerWidth < 1280) {
        setFocusReading(true);
        setMobilePanel("reader");
      }
    } else {
      setFocusReading(false);
    }
  };

  const copyCitation = async () => {
    if (!paper) return;
    try {
      await navigator.clipboard.writeText(formatCitationText(paper));
      setCitationFeedback({ message: "已复制本论文信息", error: false });
    } catch {
      setCitationFeedback({ message: "复制失败，请检查浏览器权限", error: true });
    }
  };

  useEffect(() => {
    if (!citationFeedback) return;
    const timeout = window.setTimeout(() => setCitationFeedback(null), 4000);
    return () => window.clearTimeout(timeout);
  }, [citationFeedback]);

  const handleTranslationModeChange = (mode: TranslationMode) => {
    setTranslationMode(mode);
    const abstract = paper?.abstract?.trim() ?? "";
    if (mode === "original" || !abstract) return;
    const cached = translation.getCached(abstract, ABSTRACT_TRANSLATION_LANGUAGE);
    if (cached) return;
    void translation.translate({ sourceText: abstract, targetLanguage: ABSTRACT_TRANSLATION_LANGUAGE, source: "abstract" });
  };

  const handleAskSelection = (selection: PaperSelectionContext) => {
    setExpandedTranslation(null);
    expandedTranslationUiRef.current = { rightPanelTab: "assistant", mobilePanel: "assistant", focusReading: false };
    setFocusReading(false);
    setAssistantCollapsed(false);
    setTranslationSelection(null);
    cancelTranslation();
    setSelectionForQuestion(selection);
    setRightPanelTab("assistant");
    setMobilePanel("assistant");
  };

  const handleTranslateSelection = (selection: PaperSelectionContext) => {
    if (expandedTranslation) closeExpandedTranslation();
    setSelectionForQuestion(null);
    setTranslationSelection(selection);
    setExpandedTranslation(null);
    void translation.translate({ sourceText: selection.selectedText, targetLanguage: translation.targetLanguage, source: "selection", selection });
  };

  const handleLocateSelection = (selection: PaperSelectionContext) => {
    setViewMode("paper");
    setHasOpenedPaper(true);
    setMobilePanel("reader");
    setSelectionToLocate(selection);
  };

  const expandTranslation = (result: PaperTranslationResult) => {
    if (!expandedTranslation) {
      expandedTranslationUiRef.current = { rightPanelTab, mobilePanel, focusReading };
    }
    setFocusReading(false);
    setExpandedTranslation(result);
    setRightPanelTab("assistant");
    setMobilePanel("assistant");
  };

  const closeExpandedTranslation = () => {
    const previous = expandedTranslationUiRef.current;
    setExpandedTranslation(null);
    setRightPanelTab(previous.rightPanelTab);
    setMobilePanel(previous.mobilePanel);
    setFocusReading(previous.focusReading);
  };

  const enterFocusReading = () => {
    mobilePanelBeforeFocusRef.current = mobilePanel;
    setFocusReading(true);
    setMobilePanel("reader");
  };
  const exitFocusReading = () => {
    setFocusReading(false);
    setMobilePanel(mobilePanelBeforeFocusRef.current);
  };
  const showAudioGuide = () => {
    setAssistantCollapsed(false);
    setFocusReading(false);
    setRightPanelTab("info");
    setMobilePanel("assistant");
    setFocusAudioToken((current) => current + 1);
  };

  useEffect(() => {
    if (!focusReading) return;
    const handleEscape = (event: globalThis.KeyboardEvent) => {
      if (event.key !== "Escape") return;
      if (document.querySelector('[role="toolbar"][aria-label="论文选区操作"]')) return;
      if (document.querySelector('[data-paper-translation-popover="true"]')) {
        event.preventDefault();
        event.stopPropagation();
        cancelTranslation();
        setTranslationSelection(null);
        return;
      }
      exitFocusReading();
    };
    window.addEventListener("keydown", handleEscape, true);
    return () => window.removeEventListener("keydown", handleEscape, true);
  }, [focusReading, cancelTranslation]);

  const summaryText = paper?.abstract?.trim() ?? "";
  const summaryKey = JSON.stringify([paperId, paperTranslationCacheKey(summaryText, ABSTRACT_TRANSLATION_LANGUAGE)]);
  const summaryTranslation = summaryText
    ? translation.getCached(summaryText, ABSTRACT_TRANSLATION_LANGUAGE) ?? (translation.result?.source === "abstract" && translation.result.sourceText === summaryText && translation.result.targetLanguage === ABSTRACT_TRANSLATION_LANGUAGE ? translation.result : null)
    : null;
  useEffect(() => {
    if (activePaperIdRef.current === paperId) return;
    activePaperIdRef.current = paperId;
    setSelectionForQuestion(null);
    setTranslationSelection(null);
    setSelectionToLocate(null);
    setExpandedTranslation(null);
    setFocusReading(false);
    setTranslationMode("original");
    setRightPanelTab("info");
    expandedTranslationUiRef.current = { rightPanelTab: "info", mobilePanel: "reader", focusReading: false };
  }, [paperId]);

  useEffect(() => {
    if (activeTranslationUserRef.current === userId) return;
    activeTranslationUserRef.current = userId;
    cancelTranslation();
    setTranslationSelection(null);
    setSelectionToLocate(null);
    setExpandedTranslation(null);
    setTranslationMode("original");
    setFocusReading(false);
    setRightPanelTab("info");
    setMobilePanel("reader");
    expandedTranslationUiRef.current = { rightPanelTab: "info", mobilePanel: "reader", focusReading: false };
  }, [cancelTranslation, userId]);

  const loadedPaperId = paper?.id ?? null;

  useEffect(() => {
    if (!loadedPaperId || !userId || isIdentityPending) return;
    // 详情加载成功才记录；写入成功后立即更新当前账户的卡片状态。
    void apiJson<{ success: boolean; user_id: string }>(
      "/papers/view", {
        method: "POST",
        body: JSON.stringify({ paper_id: loadedPaperId }),
      },
    ).then((result) => {
      if (!result.success || result.user_id !== userId) return;
      // A visit is still in progress until the PDF's final page is reached.
      queryClient.invalidateQueries({ queryKey: paperReadStatusQueryKey(userId, loadedPaperId) });
      publishPaperRead(userId, loadedPaperId, "reading");
    }).catch(() => {});
  }, [isIdentityPending, loadedPaperId, queryClient, userId]);

  useEffect(() => {
    if (!loadedPaperId || !userId || viewMode !== "paper" || viewerState !== "ready" || mobilePanel !== "reader") return;
    const interval = window.setInterval(() => {
      const visibleSeconds = activeReadTrackerRef.current?.tick(
        userId,
        loadedPaperId,
        document.visibilityState === "visible",
        performance.now(),
      );
      if (visibleSeconds === null || visibleSeconds === undefined) return;
      recordPaperBehavior({
        userId, eventType: "active_read", paperId: loadedPaperId,
        source: "paper_detail", durationSeconds: visibleSeconds,
      });
    }, 5000);
    const resetInterval = () => activeReadTrackerRef.current?.resetInterval();
    document.addEventListener("visibilitychange", resetInterval);
    return () => {
      window.clearInterval(interval);
      document.removeEventListener("visibilitychange", resetInterval);
      resetInterval();
    };
  }, [loadedPaperId, mobilePanel, userId, viewMode, viewerState]);

  const handleReachedEnd = useCallback(() => {
    if (!loadedPaperId || !userId || isIdentityPending) return;
    void apiJson<{ success: boolean; user_id: string }>("/papers/read", {
      method: "POST",
      body: JSON.stringify({ paper_id: loadedPaperId }),
    }).then((result) => {
      if (!result.success || result.user_id !== userId) return;
      queryClient.setQueryData(paperReadStatusQueryKey(userId, loadedPaperId), "read");
      publishPaperRead(userId, loadedPaperId, "read");
    }).catch(() => {});
  }, [isIdentityPending, loadedPaperId, queryClient, userId]);
  const handleSelectionLocated = useCallback(() => setSelectionToLocate(null), []);

  return (
    <div ref={viewportRef} className="flex h-[var(--visual-viewport-height,100dvh)] min-h-0 flex-col overflow-hidden bg-background pt-[env(safe-area-inset-top)] pb-[env(safe-area-inset-bottom)] lg:h-dvh lg:p-0">
      {!paper && (
        <header className="border-b border-line bg-card px-5 py-4">
          <div className="text-sm text-primary">
            <PaperBackButton returnTo={safeReturnTo} />
          </div>
        </header>
      )}
      {isPending && <KnowledgePaperSkeleton />}
      {isError && (
        <div role="alert" className="p-8 text-center text-sm text-muted">
          <p>{error instanceof KnowledgeClientError && error.code === "NOT_FOUND" ? "未找到这篇论文" : "论文详情加载失败"}</p>
          <p className="mt-2">{error instanceof Error ? error.message : "请稍后重试"}</p>
          <button onClick={() => void refetch()} className="mt-4 text-primary">重新加载</button>
        </div>
      )}
      {paper && (
        <Tabs
          value={viewMode}
          onValueChange={handleViewModeChange}
          data-focus-reading={focusReading}
          className="paper-reading-workspace flex min-h-0 flex-1 flex-col"
        >
          <div role="group" aria-label="阅读工作区" className="flex shrink-0 gap-2 border-b border-line bg-card p-2 lg:hidden">
            <button type="button" aria-pressed={mobilePanel === "reader"} onClick={() => setMobilePanel("reader")} className="min-h-10 flex-1 rounded-lg bg-chip text-sm aria-pressed:bg-primary-soft aria-pressed:text-primary">论文阅读</button>
            <button type="button" aria-pressed={mobilePanel === "assistant"} onClick={() => setMobilePanel("assistant")} className="min-h-10 flex-1 rounded-lg bg-chip text-sm aria-pressed:bg-primary-soft aria-pressed:text-primary">工具面板</button>
          </div>
          <div
            ref={layoutRef}
            data-assistant-collapsed={assistantCollapsed}
            data-resizing={isResizing}
            data-mobile-panel={mobilePanel}
            data-focus-reading={focusReading}
            className="paper-detail-layout flex min-h-0 flex-1 flex-col lg:p-3"
            style={{ "--assistant-width": `${assistantWidthPercent}%` } as CSSProperties}
          >
            <div className="paper-reader-panel flex min-h-0 min-w-0 flex-1 flex-col overflow-hidden bg-card lg:rounded-xl lg:border lg:border-line">
              <PaperTopbar
                paper={paper}
                returnTo={safeReturnTo}
                viewMode={viewMode}
                viewerState={!paper.pdfUrl ? "no_pdf" : viewerState}
                zoom={zoom}
                setZoom={setZoom}
                focusReading={focusReading}
                onToggleFocusReading={() => focusReading ? exitFocusReading() : enterFocusReading()}
                onShowAudioGuide={showAudioGuide}
                engagement={<PaperEngagementCounts paperId={paper.id} />}
              >
                <div className="flex min-w-0 items-center">
                  <TabsList aria-label="论文内容" className="h-10 shrink-0 gap-0.5 rounded-full bg-chip p-1">
                    <TabsTrigger
                      value="abstract"
                      className="h-8 rounded-full px-3.5 text-base font-medium text-muted hover:bg-primary-soft hover:text-primary data-[state=active]:bg-card data-[state=active]:text-primary data-[state=active]:shadow-sm sm:px-4"
                    >
                      摘要
                    </TabsTrigger>
                    <TabsTrigger
                      value="paper"
                      className="h-8 rounded-full px-3.5 text-base font-medium text-muted hover:bg-primary-soft hover:text-primary data-[state=active]:bg-card data-[state=active]:text-primary data-[state=active]:shadow-sm sm:px-4"
                    >
                      全文
                    </TabsTrigger>
                  </TabsList>
                </div>
              </PaperTopbar>
              <main className="min-h-0 min-w-0 flex-1 lg:overflow-hidden">
                <div className="h-full min-h-0">
                  {viewMode === "abstract" && (
                    <div role="tabpanel" aria-label="Abstract" className="h-full overflow-y-auto">
                      <PaperAbstractView
                        key={`abstract-${paperId}`}
                        paper={paper}
                        onOpenPaper={() => handleViewModeChange("paper")}
                        actions={
                          <>
                            <PaperShareButton paper={paper} />
                            <span className="relative inline-flex shrink-0">
                            <button type="button" aria-label="复制论文引用信息" title="复制论文引用信息" onClick={() => void copyCitation()} className="inline-flex h-12 shrink-0 items-center justify-center gap-2 rounded-full border border-line bg-card px-5 text-base font-medium text-ink-2 shadow-sm transition-colors hover:border-primary/30 hover:bg-primary-soft hover:text-primary focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-primary/40">
                              <Quote aria-hidden="true" className="size-5" />
                              <span>引用</span>
                            </button>
                            {citationFeedback && <span role={citationFeedback.error ? "alert" : "status"} aria-live={citationFeedback.error ? "assertive" : "polite"} className={`absolute left-1/2 top-full z-30 mt-2 w-max max-w-[min(22rem,calc(100vw-2rem))] -translate-x-1/2 rounded-lg border bg-card px-3 py-2 text-xs shadow-card ${citationFeedback.error ? "border-danger/30 text-danger" : "border-line text-ink"}`}>{citationFeedback.message}</span>}
                            </span>
                            <CollectionPicker paperId={paper.id} buttonClassName="h-12 px-5 text-base" />
                            <PaperLikeButton paperId={paper.id} className="h-12 rounded-xl border border-line bg-card px-5 text-base font-medium text-ink-2 shadow-sm hover:border-primary/30 hover:bg-primary-soft hover:text-primary aria-pressed:border-primary/30 aria-pressed:bg-primary-soft aria-pressed:text-primary [&_svg]:size-5" />
                          </>
                        }
                        translationMode={translationMode}
                        onTranslationModeChange={handleTranslationModeChange}
                        translation={summaryTranslation}
                        translationStatus={translation.activeKey === summaryKey ? translation.status : "idle"}
                        translationError={translation.activeKey === summaryKey ? translation.error : null}
                        onRequestTranslation={() => {
                          if (summaryText.trim()) void translation.translate({ sourceText: summaryText, targetLanguage: ABSTRACT_TRANSLATION_LANGUAGE, source: "abstract" });
                        }}
                      />
                    </div>
                  )}
                  {hasOpenedPaper && (
                    <div
                      role="tabpanel"
                      aria-label="Paper"
                      aria-hidden={viewMode !== "paper"}
                      className={viewMode === "paper" ? "h-full" : "hidden"}
                    >
                      <PaperPdfViewer
                        key={paperId}
                        paperId={paperId}
                        pdfUrl={paper.pdfUrl}
                        title={paper.title}
                        zoom={zoom}
                        setZoom={setZoom}
                        onViewerStateChange={setViewerState}
                        onReachedEnd={handleReachedEnd}
                        onAnnotationCreated={(kind) => { if (kind === "note") { setFocusReading(false); setAssistantCollapsed(false); setRightPanelTab("notes"); setMobilePanel("assistant"); } }}
                        onAskAISelection={handleAskSelection}
                        onTranslateSelection={handleTranslateSelection}
                        translationSelection={translationSelection}
                        translation={translation}
                        onExpandTranslation={expandTranslation}
                        onTranslationSaved={() => { setRightPanelTab("notes"); setMobilePanel("assistant"); }}
                        onOpenNote={(item: AnnotationItem) => { setAnnotationFocus((current) => ({ id: item.id, token: (current?.token ?? 0) + 1 })); setFocusReading(false); setAssistantCollapsed(false); setRightPanelTab("notes"); setMobilePanel("assistant"); }}
                        onCloseTranslation={() => { translation.cancel(); setTranslationSelection(null); }}
                        targetSelection={selectionToLocate}
                        onSelectionLocated={handleSelectionLocated}
                      />
                    </div>
                  )}
                </div>
              </main>
            </div>
            {!assistantCollapsed && (
              <div
                role="separator"
                aria-label="调整论文阅读器和 Assistant 面板宽度"
                aria-orientation="vertical"
                aria-valuemin={0}
                aria-valuemax={100}
                aria-valuenow={Math.round(assistantWidthPercent)}
                tabIndex={0}
                className="paper-layout-resizer hidden lg:flex"
                onKeyDown={handleResizeKeyDown}
                onPointerDown={(event) => {
                  event.preventDefault();
                  event.currentTarget.setPointerCapture(event.pointerId);
                  setIsResizing(true);
                  resizeAssistant(event.clientX);
                }}
                onPointerMove={(event) => {
                  if (event.currentTarget.hasPointerCapture(event.pointerId)) {
                    resizeAssistant(event.clientX);
                  }
                }}
                onPointerUp={(event) => {
                  if (event.currentTarget.hasPointerCapture(event.pointerId)) {
                    event.currentTarget.releasePointerCapture(event.pointerId);
                  }
                  setIsResizing(false);
                }}
                onLostPointerCapture={() => setIsResizing(false)}
              >
                <span aria-hidden="true" />
              </div>
            )}
            <PaperRightPanel
              key={`assistant-${paperId}`}
              paper={paper}
              tab={rightPanelTab}
              onTabChange={setRightPanelTab}
              focusCitationToken={0}
              focusAudioToken={focusAudioToken}
              translationMode={translationMode}
              onTranslationModeChange={handleTranslationModeChange}
              onLocate={(item) => { setViewMode("paper"); setHasOpenedPaper(true); setMobilePanel("reader"); requestLocation(item); }}
              selectionForQuestion={selectionForQuestion}
              onRemoveQuestionSelection={() => setSelectionForQuestion(null)}
              translation={{ ...translation, selection: translationSelection, onClearSelection: () => { translation.cancel(); setTranslationSelection(null); }, onExpand: expandTranslation, onSaved: () => { setRightPanelTab("notes"); setMobilePanel("assistant"); }, onLocateSelection: handleLocateSelection }}
              expandedTranslation={expandedTranslation}
              focusedAnnotationId={annotationFocus?.id ?? null}
              annotationFocusToken={annotationFocus?.token ?? 0}
              onCloseTranslation={closeExpandedTranslation}
              onCollapse={() => setAssistantCollapsed(true)}
              onMobileClose={() => setMobilePanel("reader")}
            />
            {assistantCollapsed && (
              <div className="hidden min-h-12 items-center justify-center border-t border-line bg-card lg:flex lg:min-h-0 lg:items-start lg:justify-end lg:rounded-xl lg:border lg:pr-3 lg:pt-2">
                <button
                  type="button"
                  aria-label="展开 Assistant"
                  title="展开 Assistant"
                  className="inline-flex size-9 items-center justify-center rounded-lg text-muted transition-colors hover:bg-primary-soft hover:text-primary"
                  onClick={() => {
                    setAssistantWidthPercent(DEFAULT_ASSISTANT_WIDTH_PERCENT);
                    setAssistantCollapsed(false);
                  }}
                >
                  <PanelRightOpen className="size-[18px]" />
                </button>
              </div>
            )}
          </div>
        </Tabs>
      )}
    </div>
  );
}
