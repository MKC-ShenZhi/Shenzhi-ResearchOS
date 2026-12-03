"use client";

import { useState } from "react";
import Image from "next/image";
import Link from "next/link";
import { useQueries } from "@tanstack/react-query";
import { BffKnowledgeClient } from "@/clients/knowledge/bff";
import { scholarAvatarSource, scholarInitials } from "@/features/knowledge/scholars/presentation";
import { scholarHref } from "@/lib/navigation/scholar";
import type { ScholarProfile } from "@/clients/knowledge/scholar-profiles";

type PaperAuthor = string | { name: string; avatarUrl?: string | null };

function normalizedName(value?: string | null) {
  return value?.normalize("NFKC").trim().replace(/\s+/g, " ").toLocaleLowerCase() ?? "";
}

function matchedScholar(author: PaperAuthor, profiles: ScholarProfile[]) {
  const name = typeof author === "string" ? author : author.name;
  const target = normalizedName(name);
  const matches = profiles.filter((profile) =>
    [profile.name_en, profile.name_zh, ...(profile.aliases ?? [])]
      .some((candidate) => normalizedName(candidate) === target),
  );
  return matches.length === 1 ? matches[0] : null;
}

export function PaperAuthors({
  authors,
  collapsedCount = 6,
  compact = false,
}: {
  authors: PaperAuthor[];
  collapsedCount?: number;
  compact?: boolean;
}) {
  const [expanded, setExpanded] = useState(false);
  const [failedImages, setFailedImages] = useState<Record<string, string>>({});
  const lookups = useQueries({
    queries: authors.map((entry) => {
      const name = typeof entry === "string" ? entry : entry.name;
      const query = name.trim();
      return {
        queryKey: ["knowledge", "paper-author-scholar", normalizedName(query)],
        queryFn: ({ signal }: { signal: AbortSignal }) =>
          new BffKnowledgeClient().searchScholarProfiles(query, 10, 0, signal),
        enabled: Boolean(query),
        staleTime: 5 * 60_000,
        retry: false,
      };
    }),
  });
  if (authors.length === 0) {
    return <p className="text-sm text-muted">作者信息暂不可用</p>;
  }

  const collapsible = authors.length > collapsedCount;
  const visibleAuthors = collapsible && !expanded
    ? authors.slice(0, collapsedCount)
    : authors;

  return (
    <div aria-label="论文作者" className="min-w-0 text-sm leading-6 text-ink-2">
      <ul className={`flex min-w-0 flex-wrap ${compact ? "gap-x-2.5 gap-y-1.5" : "gap-x-3 gap-y-2"}`}>
        {visibleAuthors.map((entry, index) => {
          const author = typeof entry === "string" ? { name: entry, avatarUrl: null } : entry;
          const scholar = matchedScholar(entry, lookups[index]?.data?.items ?? []);
          const avatarUrl = author.avatarUrl ?? scholar?.avatar_path ?? null;
          const safeAvatar = scholarAvatarSource(avatarUrl, failedImages[author.name] ?? null);
          const initial = scholarInitials(author.name);
          return (
            <li key={`${author.name}-${index}`} className={`inline-flex min-w-0 max-w-full items-center ${compact ? "gap-1.5 text-[13px]" : "gap-2 text-sm"}`}>
              {scholar ? <Link href={scholarHref(scholar.scholar_id)} aria-label={`查看学者资料：${author.name}`} className={`inline-flex min-w-0 max-w-full items-center ${compact ? "gap-1.5" : "gap-2"} rounded-full text-ink-2 transition-colors hover:text-primary focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-primary`}>
                <span aria-hidden="true" className={`relative inline-flex shrink-0 items-center justify-center overflow-hidden rounded-full border border-primary/10 bg-primary-soft font-medium tracking-wide text-primary ${compact ? "size-7 text-xs" : "size-8 text-sm"}`}>
                  {safeAvatar ? <Image src={safeAvatar} alt="" fill sizes={compact ? "28px" : "32px"} unoptimized className="object-cover" onError={() => setFailedImages((current) => ({ ...current, [author.name]: safeAvatar }))} /> : initial}
                </span>
                <span className="break-words">{author.name}</span>
              </Link> : <>
                <span aria-hidden="true" className={`relative inline-flex shrink-0 items-center justify-center overflow-hidden rounded-full border border-primary/10 bg-primary-soft font-medium tracking-wide text-primary ${compact ? "size-7 text-xs" : "size-8 text-sm"}`}>
                  {safeAvatar ? <Image src={safeAvatar} alt="" fill sizes={compact ? "28px" : "32px"} unoptimized className="object-cover" onError={() => setFailedImages((current) => ({ ...current, [author.name]: safeAvatar }))} /> : initial}
                </span>
                <span className="break-words">{author.name}</span>
              </>}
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
