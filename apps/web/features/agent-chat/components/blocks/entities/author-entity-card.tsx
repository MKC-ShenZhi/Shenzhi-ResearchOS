"use client";

import { useState } from "react";
import Link from "next/link";
import { ArrowUpRight } from "lucide-react";
import { scholarHref } from "@/lib/navigation/scholar";
import { scholarInitials } from "@/features/knowledge/scholars/presentation";
import type { AuthorData } from "../../../../../clients/backend/agent-message";
import type { CitationTarget } from "../../citation-markers";
import { ReferenceMarkers } from "../../reference-markers";
import { authorPresentation } from "./author-presentation";

export function AuthorEntityCard({ title, entityId, data, referenceIds, citations }: {
  title: string; entityId: string; data?: AuthorData | null;
  referenceIds?: readonly string[] | null; citations: readonly CitationTarget[];
}) {
  const [failedSrc, setFailedSrc] = useState<string | null>(null);
  const href = scholarHref(entityId);
  const view = authorPresentation(title, data);
  const src = data?.avatar_path;
  return (
    <section aria-label="学者卡片" className="@container w-full min-w-0 max-w-xl rounded-xl border border-line bg-card p-4">
      <span className="inline-flex rounded-full bg-primary-soft px-2.5 py-0.5 text-xs font-semibold text-primary">学者</span>
      <div className="mt-3 flex items-start gap-3">
        <span className="flex size-14 shrink-0 items-center justify-center overflow-hidden rounded-full bg-primary-soft text-lg font-semibold text-primary">
          {src && src !== failedSrc ? (
            // Dynamic resource URLs follow the same contract as ImageBlock.
            // eslint-disable-next-line @next/next/no-img-element
            <img src={src} alt={`${title}的头像`} onError={() => setFailedSrc(src)} className="size-full object-cover" />
          ) : <span aria-label={`${title}的占位头像`}>{scholarInitials(view.avatarName)}</span>}
        </span>
        <div className="min-w-0 flex-1 space-y-1">
          <h3 className="text-base leading-6 font-semibold break-words text-ink">
            <Link href={href} prefetch={false} className="hover:text-primary focus-visible:outline-2 focus-visible:outline-primary">{title}</Link>
            <span className="inline-block align-super whitespace-nowrap leading-none font-normal [&_sup]:static [&_sup]:align-baseline">
              <ReferenceMarkers referenceIds={referenceIds} citations={citations} />
            </span>
          </h3>
          {view.secondaryName && <p className="text-sm leading-5 break-words text-muted">{view.secondaryName}</p>}
          {view.affiliation && <p className="text-xs leading-5 break-words text-muted">{view.affiliation}</p>}
          {view.topics.length > 0 && <ul aria-label="研究主题" className="flex flex-wrap gap-1.5 pt-1">
            {view.topics.map((topic, index) => <li key={index} className="max-w-full rounded-md border border-primary/20 bg-primary-soft/40 px-2 py-0.5 text-xs leading-5 break-words text-ink-2">{topic}</li>)}
          </ul>}
        </div>
      </div>
      {view.bio && <p className="mt-3 line-clamp-2 text-sm leading-6 break-words text-ink-2">{view.bio}</p>}
      {view.metrics.length > 0 && <dl aria-label="学术统计" className="mt-4 grid grid-cols-2 gap-3 border-t border-line/70 pt-3 @min-[28rem]:grid-cols-4">
        {view.metrics.map((metric) => <div key={metric.key} className="min-w-0 border-l border-line pl-3">
          <dt className="text-xs leading-5 text-muted">{metric.label}</dt>
          <dd className="mt-1 text-xl leading-7 font-semibold break-words text-ink tabular-nums">{metric.value}</dd>
        </div>)}
      </dl>}
      <div className="mt-3 flex justify-end border-t border-line/70 pt-2">
        <Link href={href} prefetch={false} className="inline-flex items-center gap-1 text-xs leading-5 text-primary hover:underline focus-visible:outline-2 focus-visible:outline-primary">
          查看学者详情<ArrowUpRight aria-hidden className="size-3.5" />
        </Link>
      </div>
    </section>
  );
}
