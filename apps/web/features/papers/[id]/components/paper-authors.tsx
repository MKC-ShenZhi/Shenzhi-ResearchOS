"use client";

import { useState } from "react";

export function PaperAuthors({
  authors,
  collapsedCount = 6,
}: {
  authors: string[];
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
      <p className="break-words">
        {visibleAuthors.map((author, index) => (
          <span key={`${author}-${index}`}>
            {index > 0 && <span aria-hidden="true" className="px-1.5 text-faint">·</span>}
            {author}
          </span>
        ))}
      </p>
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
