"use client";

import { useState } from "react";
import Link from "next/link";
import { LatexRenderer } from "@/components/renderers/latex-renderer";
import type { Reference } from "../../../clients/backend/agent-message";
import { referenceCardDetails, referenceLink, REFERENCE_TYPE } from "./message-presentation";

/** One field layout for hover previews and the selected message's source list. */
export function ReferenceCard({ reference, number, preview = false }: {
  reference: Reference; number: number; preview?: boolean;
}) {
  const [expanded, setExpanded] = useState(false);
  const link = referenceLink(reference);
  const metadata = referenceCardDetails(reference);
  const typeLabel = reference.type === "paper"
    ? reference.entity_id?.trim() ? "站内论文" : "站外论文"
    : REFERENCE_TYPE[reference.type];
  const abstract = reference.abstract?.trim();
  const title = <LatexRenderer content={reference.title} inline />;
  const titleClass = "after:absolute after:inset-0 after:rounded-xl hover:text-primary focus-visible:outline-2 focus-visible:outline-primary";
  return <div className="relative rounded-xl border border-line/60 bg-card p-4 text-left transition-colors hover:bg-chip/50">
    <div className="mb-2 flex items-start justify-between gap-3 text-[11px] leading-5 text-muted">
      <div className="flex min-w-0 flex-wrap items-center gap-x-2 gap-y-1">
        {metadata && <p className="break-words" title={reference.authors?.join("、")}>{metadata}</p>}
        <span className="inline-flex rounded bg-chip px-1.5 text-ink-2">{typeLabel}</span>
      </div>
      <span className="shrink-0 rounded bg-chip px-1.5" aria-label={`来源 ${number}`}>{number}</span>
    </div>
    <h3 className="break-words text-sm leading-6 font-semibold text-ink">
      {link?.external
        ? <a href={link.href} target="_blank" rel="noopener noreferrer" aria-label={`打开来源：${reference.title}`} className={titleClass}>{title}</a>
        : link
          ? <Link href={link.href} prefetch={false} aria-label={`打开来源：${reference.title}`} className={titleClass}>{title}</Link>
          : title}
    </h3>
    {abstract && <p className={`${expanded && !preview ? "" : "line-clamp-2 "}mt-2 break-words text-xs leading-5 text-muted`}>{abstract}</p>}
    {!preview && abstract && abstract.length > 120 && <button type="button" aria-expanded={expanded}
      onClick={() => setExpanded((value) => !value)}
      className="relative z-10 mt-1 text-xs text-primary hover:underline focus-visible:outline-2 focus-visible:outline-primary">
      {expanded ? "收起摘要" : "展开摘要"}
    </button>}
  </div>;
}
