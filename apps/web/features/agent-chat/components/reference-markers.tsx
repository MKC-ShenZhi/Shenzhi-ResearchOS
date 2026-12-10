import type { CitationTarget } from "./citation-markers";
import { ReferenceCitation } from "./reference-citation";

/** Non-Markdown blocks share the message's numbering and pending-source state. */
export function ReferenceMarkers({ referenceIds, citations }: {
  referenceIds?: readonly string[] | null; citations: readonly CitationTarget[];
}) {
  return [...new Set(referenceIds ?? [])].map((id) => {
    const source = citations.find((item) => item.id === id);
    if (!source) return null;
    return <sup key={id} className="ml-1 inline-flex align-super text-[10px] leading-none">
      <ReferenceCitation citation={source} />
    </sup>;
  });
}
