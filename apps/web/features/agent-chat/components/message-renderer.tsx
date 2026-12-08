"use client";

import { useCallback, useId, useMemo, useState } from "react";
import type { AgentMessage } from "../../../clients/backend/agent-message";
import { BlockRenderer } from "./block-renderer";
import { ReferencesRenderer } from "./references-renderer";
import { citationTargets, citedReferenceIds, messageTime, MESSAGE_STATUS } from "./message-presentation";
import { ReferenceWorkspace, useReferenceWorkspace } from "./reference-workspace";
import { messageDocument } from "./message-document";
import { StreamdownRenderer } from "./streamdown-renderer";

type MessageRendererProps = {
  message: AgentMessage; activeBlockId?: string | null; isStreaming?: boolean;
  appearance?: "card" | "document";
};

export function MessageRenderer(props: MessageRendererProps) {
  const workspace = useReferenceWorkspace();
  return workspace ? <MessageContent {...props} />
    : <ReferenceWorkspace mode="overlay" className="block min-w-0"><MessageContent {...props} /></ReferenceWorkspace>;
}

function MessageContent({ message, isStreaming = false, appearance = "card" }: MessageRendererProps) {
  const anchorPrefix = `agent-message-${useId().replace(/[^a-zA-Z0-9_-]/g, "_")}`;
  const time = messageTime(message.created_at);
  const [slotNonce] = useState(() => globalThis.crypto.randomUUID());
  const document = useMemo(() => messageDocument(message.blocks, slotNonce), [message.blocks, slotNonce]);
  const messageSlots = useMemo(() => document.slots.map((slot) => slot.token), [document]);
  const { citations, references } = useMemo(() => {
    const ids = citedReferenceIds(message.blocks);
    const sources = new Map(message.references.map((reference) => [reference.id, reference]));
    return { citations: citationTargets(message.references, anchorPrefix, ids, message.status === "running"),
      references: ids.flatMap((id) => sources.has(id) ? [sources.get(id)!] : []) };
  }, [message.blocks, message.references, message.status, anchorPrefix]);
  const renderEmbeddedBlock = useCallback((index: number) => {
    const slot = document.slots[index];
    return slot ? <BlockRenderer block={slot.block} citations={citations} /> : null;
  }, [document.slots, citations]);
  return (
    <article aria-label="AI 回复" className={appearance === "document"
      ? "min-w-0 bg-transparent"
      : "min-w-0 rounded-2xl border border-line bg-card px-4 py-3 sm:px-5 sm:py-4"}>
      <div className="mb-3 flex flex-wrap items-center gap-x-3 gap-y-1 text-xs text-muted">
        {time && <time dateTime={time.dateTime}>{time.label}</time>}
        <span role="status" aria-live="polite">{MESSAGE_STATUS[message.status]}</span>
      </div>
      {/* A block ending does not end the message or replace its embedded components. */}
      <StreamdownRenderer content={document.content} messageSlots={messageSlots}
        renderMessageBlock={renderEmbeddedBlock} citations={citations}
        isStreaming={isStreaming && message.status === "running"} />
      <ReferencesRenderer references={references} messageId={message.id} citations={citations} />
    </article>
  );
}
