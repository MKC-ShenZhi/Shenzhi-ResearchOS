"use client";

import { useState } from "react";
import Image from "next/image";
import Link from "next/link";
import type { KnowledgePaperAuthor } from "@/clients/knowledge";
import { scholarAvatarSource, scholarInitials } from "@/features/knowledge/scholars/presentation";
import { scholarHref } from "@/lib/navigation/scholar";

export function PaperAuthors({
  authors,
  collapsedCount = 6,
  compact = false,
}: {
  authors?: Array<KnowledgePaperAuthor | string> | null;
  collapsedCount?: number;
  compact?: boolean;
}) {
  const [expanded, setExpanded] = useState(false);
  const [failedImages, setFailedImages] = useState<Record<string, string>>({});
  const entries = (Array.isArray(authors) ? authors : []).map((entry) => {
    if (typeof entry === "string") {
      return { name: entry, scholarId: null, avatarPath: null, institutions: [] };
    }
    const raw = entry as KnowledgePaperAuthor & {
      scholar_id?: string | null;
      avatar_path?: string | null;
    };
    return {
      ...raw,
      scholarId: raw.scholarId ?? raw.scholar_id ?? null,
      avatarPath: raw.avatarPath ?? raw.avatar_path ?? null,
      institutions: raw.institutions ?? [],
    };
  });
  if (entries.length === 0) {
    return <p className="text-sm text-muted">作者信息暂不可用</p>;
  }

  const collapsible = entries.length > collapsedCount;
  const visibleAuthors = collapsible && !expanded
    ? entries.slice(0, collapsedCount)
    : entries;

  return (
    <div aria-label="论文作者" className="min-w-0 text-sm leading-6 text-ink-2">
      <ul className={`flex min-w-0 flex-wrap ${compact ? "gap-x-2.5 gap-y-1.5" : "gap-x-3 gap-y-2"}`}>
        {visibleAuthors.map((entry, index) => {
          const author = entry;
          const imageKey = `${index}:${author.avatarPath ?? ""}`;
          const safeAvatar = scholarAvatarSource(author.avatarPath, failedImages[imageKey] ?? null);
          const initial = scholarInitials(author.name);
          const content = <>
            <span aria-hidden="true" className={`relative inline-flex shrink-0 items-center justify-center overflow-hidden rounded-full border border-primary/10 bg-primary-soft font-medium tracking-wide text-primary ${compact ? "size-7 text-xs" : "size-8 text-sm"}`}>
              {safeAvatar ? <Image src={safeAvatar} alt="" fill sizes={compact ? "28px" : "32px"} unoptimized className="object-cover" onError={() => setFailedImages((current) => ({ ...current, [imageKey]: safeAvatar }))} /> : initial}
            </span>
            <span className="break-words">{author.name}</span>
          </>;
          return (
            <li key={`${author.name}-${index}`} className="min-w-0 max-w-full">
              {author.scholarId ? (
                <Link
                  href={scholarHref(author.scholarId)}
                  aria-label={`查看学者资料：${author.name}`}
                  className={`inline-flex min-w-0 max-w-full items-center ${compact ? "gap-1.5 text-[13px]" : "gap-2 text-sm"} rounded-full text-ink-2 transition-colors hover:text-primary focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-primary`}
                >
                  {content}
                </Link>
              ) : (
                <span className={`inline-flex min-w-0 max-w-full items-center ${compact ? "gap-1.5 text-[13px]" : "gap-2 text-sm"} text-ink-2`}>
                  {content}
                </span>
              )}
              {author.institutions.length > 0 && (
                <ul aria-label={`${author.name} 的署名机构`} className="mt-1 flex flex-wrap gap-x-2 gap-y-1 pl-10 text-xs leading-5 text-muted">
                  {author.institutions.map((institution, institutionIndex) => (
                    <li key={`${institution.id ?? institution.name}-${institutionIndex}`} className="inline-flex min-w-0 items-center gap-1">
                      {institution.path && <Image src={institution.path} alt="" width={16} height={16} unoptimized className="size-4 shrink-0 rounded-sm object-contain" />}
                      <span className="break-words">{institution.name}</span>
                    </li>
                  ))}
                </ul>
              )}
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
          {expanded ? "收起作者" : `展开全部 ${entries.length} 位作者`}
        </button>
      )}
    </div>
  );
}
