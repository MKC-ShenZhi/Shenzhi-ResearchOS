"use client";

import { useState } from "react";
import Image from "next/image";

type PaperAuthor = string | { name: string; avatarUrl?: string | null };

export function PaperAuthors({
  authors,
  collapsedCount = 6,
}: {
  authors: PaperAuthor[];
  collapsedCount?: number;
}) {
  const [expanded, setExpanded] = useState(false);
  if (authors.length === 0) {
    return <p className="text-sm text-muted">作者信息暂不可用</p>;
  }

  const collapsible = authors.length > collapsedCount;
  const visibleAuthors = collapsible && !expanded
    ? authors.slice(0, collapsedCount)
    : authors;

  return (
    <div aria-label="论文作者" className="min-w-0 text-sm leading-6 text-ink-2">
      <ul className="flex min-w-0 flex-wrap gap-x-3 gap-y-2">
        {visibleAuthors.map((entry, index) => {
          const author = typeof entry === "string" ? { name: entry, avatarUrl: null } : entry;
          const initial = Array.from(author.name.trim())[0] ?? "?";
          return (
            <li key={`${author.name}-${index}`} className="inline-flex min-w-0 max-w-full items-center gap-1.5">
              <span aria-hidden="true" className="relative inline-flex size-6 shrink-0 items-center justify-center overflow-hidden rounded-full bg-primary-soft text-[11px] font-medium text-primary">
                {author.avatarUrl ? <Image src={author.avatarUrl} alt="" fill sizes="24px" unoptimized className="object-cover" /> : initial}
              </span>
              <span className="break-words">{author.name}</span>
            </li>
          );
        })}
      </ul>
      {collapsible && (
        <button
          type="button"
          aria-expanded={expanded}
          onClick={() => setExpanded((current) => !current)}
          className="mt-1 rounded-md px-1 text-primary hover:bg-primary-soft"
        >
          {expanded ? "收起作者" : `展开全部 ${authors.length} 位作者`}
        </button>
      )}
    </div>
  );
}
