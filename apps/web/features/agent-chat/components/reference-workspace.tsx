"use client";

import { createContext, useCallback, useContext, useEffect, useMemo, useRef, useState, useSyncExternalStore, type ReactNode } from "react";
import { X } from "lucide-react";
import { cn } from "@/lib/utils";
import type { Reference } from "../../../clients/backend/agent-message";
import type { CitationTarget } from "./citation-markers";
import { ReferenceCard } from "./reference-card";

interface Selection { messageId: string; references: readonly Reference[]; citations: readonly CitationTarget[] }
interface Workspace {
  activeMessageId: string | null;
  closeMessage: (messageId: string) => void;
  openMessage: (messageId: string, references: readonly Reference[], citations: readonly CitationTarget[]) => void;
  updateMessage: (messageId: string, references: readonly Reference[], citations: readonly CitationTarget[]) => void;
  openSingle: (citation: CitationTarget) => void;
}
const Context = createContext<Workspace | null>(null);
export const useReferenceWorkspace = () => useContext(Context);
const desktopSnapshot = () => window.matchMedia("(min-width: 1024px)").matches;
const serverSnapshot = () => false;
function subscribeDesktop(update: () => void) {
  const query = window.matchMedia("(min-width: 1024px)");
  query.addEventListener("change", update);
  return () => query.removeEventListener("change", update);
}

/** One source panel per conversation, shared by all of its message renderers. */
export function ReferenceWorkspace({ children, className, mode = "dock" }: {
  children: ReactNode; className?: string; mode?: "dock" | "overlay";
}) {
  const [selection, setSelection] = useState<Selection | null>(null);
  const panel = useRef<HTMLElement>(null);
  const closeButton = useRef<HTMLButtonElement>(null);
  const desktop = useSyncExternalStore(subscribeDesktop, desktopSnapshot, serverSnapshot);
  const modal = mode === "overlay" || !desktop;
  const close = useCallback(() => setSelection(null), []);
  const closeMessage = useCallback((messageId: string) => {
    setSelection((previous) => previous?.messageId === messageId ? null : previous);
  }, []);
  const openMessage = useCallback<Workspace["openMessage"]>((messageId, references, citations) => {
    setSelection((previous) => previous?.messageId === messageId ? null : { messageId, references, citations });
  }, []);
  const updateMessage = useCallback<Workspace["updateMessage"]>((messageId, references, citations) => {
    setSelection((previous) => previous?.messageId !== messageId ? previous
      : references.length === 0 ? null
        : previous.references === references && previous.citations === citations ? previous : { messageId, references, citations });
  }, []);
  const openSingle = useCallback((citation: CitationTarget) => {
    if (citation.reference) setSelection({ messageId: `single:${citation.id}`, references: [citation.reference], citations: [citation] });
  }, []);
  const value = useMemo(() => ({ openMessage, updateMessage, openSingle, closeMessage, activeMessageId: selection?.messageId ?? null }),
    [openMessage, updateMessage, openSingle, closeMessage, selection?.messageId]);
  const selectedMessage = selection?.messageId;
  useEffect(() => {
    if (!selectedMessage) return;
    const previousFocus = document.activeElement as HTMLElement | null;
    const previousOverflow = document.body.style.overflow;
    if (modal) document.body.style.overflow = "hidden";
    closeButton.current?.focus();
    const onKeyDown = (event: KeyboardEvent) => {
      if (event.key === "Escape") { event.preventDefault(); close(); }
      if (event.key !== "Tab" || !modal) return;
      const items = [...panel.current?.querySelectorAll<HTMLElement>('a[href],button:not([disabled]),[tabindex="0"]') ?? []]
        .filter((item) => item.getClientRects().length > 0);
      const first = items[0], last = items.at(-1);
      if (event.shiftKey && (document.activeElement === first || !panel.current?.contains(document.activeElement))) {
        event.preventDefault(); last?.focus();
      } else if (!event.shiftKey && (document.activeElement === last || !panel.current?.contains(document.activeElement))) {
        event.preventDefault(); first?.focus();
      }
    };
    document.addEventListener("keydown", onKeyDown);
    return () => {
      document.removeEventListener("keydown", onKeyDown);
      if (modal) document.body.style.overflow = previousOverflow;
      if (previousFocus?.isConnected) previousFocus.focus();
    };
  }, [selectedMessage, modal, close]);
  return <Context.Provider value={value}>
    <div className={cn("relative flex min-h-0 min-w-0", className)}>
      {children}
      {selection && <>
        {modal && <button type="button" aria-label="关闭消息来源" onClick={close} className="fixed inset-0 z-40 bg-black/30" />}
        <aside ref={panel} aria-label="消息来源详情" role="dialog" aria-modal={modal || undefined}
          className={cn("z-50 flex min-h-0 flex-col border-l border-line bg-card",
            modal ? "fixed inset-y-0 right-0 w-[min(92vw,400px)] shadow-pop" : "relative w-[380px] max-w-[42%] shrink-0")}>
          <div className="flex shrink-0 items-center justify-between border-b border-line px-4 py-4">
            <h2 className="text-sm font-semibold text-ink">消息来源（{selection.references.length}）</h2>
            <button ref={closeButton} type="button" onClick={close} aria-label="关闭来源面板"
              className="rounded-lg p-1.5 text-muted hover:bg-chip hover:text-ink focus-visible:outline-2 focus-visible:outline-primary">
              <X aria-hidden className="size-4" />
            </button>
          </div>
          <ol className="min-h-0 flex-1 space-y-3 overflow-y-auto overscroll-contain p-3">
            {selection.references.map((reference) => <li key={reference.id}>
              <ReferenceCard reference={reference} number={selection.citations.find((item) => item.id === reference.id)!.number} />
            </li>)}
          </ol>
        </aside>
      </>}
    </div>
  </Context.Provider>;
}
