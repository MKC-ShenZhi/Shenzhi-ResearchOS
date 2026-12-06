"use client";

import { useEffect } from "react";
import { ChevronRight, FileText, Globe } from "lucide-react";
import type { Reference } from "../../../clients/backend/agent-message";
import type { CitationTarget } from "./citation-markers";
import { referenceSummary } from "./message-presentation";
import { useReferenceWorkspace } from "./reference-workspace";

/** The message footer is a compact entry; details belong to the workspace panel. */
export function ReferencesRenderer({ references, messageId, citations }: {
  references: readonly Reference[]; messageId: string; citations: readonly CitationTarget[];
}) {
  const workspace = useReferenceWorkspace();
  const update = workspace?.updateMessage;
  const close = workspace?.closeMessage;
  useEffect(() => { update?.(messageId, references, citations); }, [update, messageId, references, citations]);
  useEffect(() => () => close?.(messageId), [close, messageId]);
  if (references.length === 0) return null;
  return <div className="mt-4">
    <button type="button" aria-label={`查看消息来源：${referenceSummary(references)}`} aria-haspopup="dialog"
      aria-expanded={workspace?.activeMessageId === messageId}
      onClick={() => workspace?.openMessage(messageId, references, citations)}
      className="inline-flex items-center gap-2 rounded-full border border-line bg-card px-3 py-1.5 text-xs text-ink-2 transition-colors hover:bg-chip focus-visible:outline-2 focus-visible:outline-primary">
      <span aria-hidden className="flex -space-x-1">
        {references.slice(0, 3).map((reference) => <span key={reference.id} className="flex size-5 items-center justify-center rounded-full border border-card bg-primary-soft text-primary">
          {reference.type === "paper" ? <FileText className="size-3" /> : <Globe className="size-3" />}
        </span>)}
      </span>
      {referenceSummary(references)}<ChevronRight aria-hidden className="size-3.5" />
    </button>
  </div>;
}
