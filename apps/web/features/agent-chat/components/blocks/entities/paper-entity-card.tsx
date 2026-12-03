import Link from "next/link";
import { ArrowRight } from "lucide-react";
import { LatexRenderer } from "@/components/renderers/latex-renderer";
import { paperHref } from "@/lib/navigation/paper";
import type { PaperCard } from "../../../../../clients/backend/agent-message";
import type { CitationTarget } from "../../citation-markers";
import { ReferenceMarkers } from "../../reference-markers";

export function PaperEntityCard({ title, entityId, data, referenceIds, citations }: {
  title: string; entityId: string; data?: PaperCard | null;
  referenceIds?: readonly string[] | null; citations: readonly CitationTarget[];
}) {
  const href = paperHref(entityId);
  const authors = data?.authors ?? [];
  const authorText = authors.length > 2 ? `${authors[0]} et al.` : authors.join("、");
  const metadata = [authorText, data?.venue, data?.year].filter((value) => value != null && value !== "").join(" · ");
  return (
    <section aria-label="论文卡片" className="w-full min-w-0 max-w-xl rounded-lg border border-line bg-card p-3">
      <div className="space-y-1.5">
        <span className="inline-flex rounded bg-primary/10 px-1.5 py-0.5 text-[10px] leading-4 font-medium text-primary">论文</span>
        <h3 className="text-sm leading-5 font-semibold break-words text-ink">
          <Link href={href} prefetch={false} className="hover:text-primary focus-visible:outline-2 focus-visible:outline-primary">
            <LatexRenderer content={title} inline />
          </Link>
          <ReferenceMarkers referenceIds={referenceIds} citations={citations} />
        </h3>
        {metadata && <p className="text-xs leading-5 text-muted" title={authors.length ? authors.join("、") : undefined}>{metadata}</p>}
        {data?.abstract?.trim() && <p className="line-clamp-3 text-xs leading-5 break-words text-ink-2">{data.abstract}</p>}
      </div>
      <div className="mt-2 flex justify-end">
        <Link href={href} prefetch={false} className="inline-flex items-center gap-1 text-xs leading-5 text-primary hover:underline focus-visible:outline-2 focus-visible:outline-primary">
          查看论文详情<ArrowRight aria-hidden className="size-3.5" />
        </Link>
      </div>
    </section>
  );
}
