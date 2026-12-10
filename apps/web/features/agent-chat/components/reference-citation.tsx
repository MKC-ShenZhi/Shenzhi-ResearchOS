"use client";

import Link from "next/link";
import { useEffect, useId, useLayoutEffect, useRef, useState } from "react";
import { createPortal } from "react-dom";
import type { CitationTarget } from "./citation-markers";
import { referenceLink } from "./message-presentation";
import { ReferenceCard } from "./reference-card";
import { useReferenceWorkspace } from "./reference-workspace";

/** Generated AST anchors identify citations; actual clicks use the source URL. */
export function ReferenceCitation({ citation }: { citation: CitationTarget }) {
  const [open, setOpen] = useState(false);
  const [position, setPosition] = useState<{ top: number; left: number } | null>(null);
  const trigger = useRef<HTMLSpanElement>(null);
  const popup = useRef<HTMLDivElement>(null);
  const timer = useRef<ReturnType<typeof setTimeout> | null>(null);
  const popupId = useId();
  const workspace = useReferenceWorkspace();
  const source = citation.reference;
  const link = source ? referenceLink(source) : null;
  const cancelClose = () => { if (timer.current) clearTimeout(timer.current); };
  const show = () => { cancelClose(); if (source) setOpen(true); };
  const hideSoon = () => { cancelClose(); timer.current = setTimeout(() => setOpen(false), 160); };
  useEffect(() => () => { if (timer.current) clearTimeout(timer.current); }, []);
  useLayoutEffect(() => {
    if (!open || !source) return;
    const update = () => {
      const anchor = trigger.current?.getBoundingClientRect();
      const card = popup.current?.getBoundingClientRect();
      if (!anchor || !card) return;
      const left = Math.max(12, Math.min(anchor.left, window.innerWidth - card.width - 12));
      const above = anchor.top - card.height - 8;
      const top = above >= 12 ? above : Math.max(12, Math.min(anchor.bottom + 8, window.innerHeight - card.height - 12));
      setPosition({ top, left });
    };
    const escape = (event: KeyboardEvent) => { if (event.key === "Escape") setOpen(false); };
    const outside = (event: Event) => {
      const target = event.target as Node | null;
      if (!trigger.current?.contains(target) && !popup.current?.contains(target)) setOpen(false);
    };
    const observer = new ResizeObserver(update);
    if (popup.current) observer.observe(popup.current);
    update();
    window.addEventListener("resize", update);
    window.addEventListener("scroll", update, true);
    document.addEventListener("keydown", escape);
    document.addEventListener("click", outside);
    return () => {
      observer.disconnect();
      window.removeEventListener("resize", update);
      window.removeEventListener("scroll", update, true);
      document.removeEventListener("keydown", escape);
      document.removeEventListener("click", outside);
    };
  }, [open, source]);
  const classes = "inline-flex min-h-5 min-w-5 items-center justify-center rounded-full bg-chip px-1.5 font-normal text-ink-2 no-underline transition-colors hover:bg-primary-soft hover:text-primary focus-visible:outline-2 focus-visible:outline-primary";
  const label = `查看参考来源 ${citation.number}：${citation.title}`;
  return <span ref={trigger} className="inline-flex" onMouseEnter={show} onMouseLeave={hideSoon}
    onFocus={show} onBlur={(event) => { if (!popup.current?.contains(event.relatedTarget as Node | null)) hideSoon(); }}>
    {citation.pending
      ? <span aria-label={`参考来源 ${citation.number} 正在整理`} className={classes}>{citation.number}</span>
      : link?.external
        ? <a href={link.href} target="_blank" rel="noopener noreferrer" aria-label={label} aria-controls={open ? popupId : undefined} className={classes}>{citation.number}</a>
        : link
          ? <Link href={link.href} prefetch={false} aria-label={label} aria-controls={open ? popupId : undefined} className={classes}>{citation.number}</Link>
          : <button type="button" aria-label={label} className={classes} onClick={() => workspace?.openSingle(citation)}>{citation.number}</button>}
    {open && source && createPortal(<div ref={popup} id={popupId} role="dialog" aria-label="参考来源预览"
      onMouseEnter={cancelClose} onMouseLeave={hideSoon} onFocus={cancelClose}
      onBlur={(event) => { if (!trigger.current?.contains(event.relatedTarget as Node | null) && !event.currentTarget.contains(event.relatedTarget as Node | null)) hideSoon(); }}
      className="fixed z-[70] max-h-[calc(100dvh-24px)] w-[min(380px,calc(100vw-24px))] overflow-y-auto rounded-xl shadow-pop"
      style={{ top: position?.top ?? 0, left: position?.left ?? 0, visibility: position ? "visible" : "hidden" }}>
      <ReferenceCard reference={source} number={citation.number} preview />
    </div>, document.body)}
  </span>;
}
