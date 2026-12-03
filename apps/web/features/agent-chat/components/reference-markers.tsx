import type { CitationTarget } from "./citation-markers";

/** Non-Markdown blocks share the message's numbering and pending-source state. */
export function ReferenceMarkers({ referenceIds, citations }: {
  referenceIds?: readonly string[] | null; citations: readonly CitationTarget[];
}) {
  return [...new Set(referenceIds ?? [])].map((id) => {
    const source = citations.find((item) => item.id === id);
    if (!source) return null;
    const className = "inline-flex min-h-5 min-w-5 items-center justify-center rounded-full bg-chip px-1.5";
    return <sup key={id} className="ml-1 inline-flex align-super text-[10px] leading-none">
      {source.pending
        ? <span aria-label={`参考来源 ${source.number} 正在整理`} className={className}>{source.number}</span>
        : <a href={source.href} title={source.title} aria-label={`查看参考来源 ${source.number}：${source.title}`}
          className={`${className} text-ink-2 no-underline hover:text-primary focus-visible:outline-2 focus-visible:outline-primary`}>{source.number}</a>}
    </sup>;
  });
}
