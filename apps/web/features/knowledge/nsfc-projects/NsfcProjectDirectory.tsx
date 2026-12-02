"use client";

import { useInfiniteQuery } from "@tanstack/react-query";
import { ArrowUpRight, Search, X } from "lucide-react";
import Link from "next/link";
import { useRouter, useSearchParams } from "next/navigation";
import { useEffect, useRef } from "react";
import { searchNsfcProjects, type ProjectSummary } from "@/clients/knowledge/nsfc-projects";
import { nsfcDirectoryHref } from "./navigation";

const pageSize = 20;

function ProjectCard({ project, detailQuery }: { project: ProjectSummary; detailQuery: string }) {
  const metadata = [
    ["批准号", project.awardNumber],
    ["批准年份", `${project.awardYear} 年`],
  ];
  const facts = [
    ["依托单位", project.institutions.join("、")],
    ["项目负责人", project.principalInvestigators?.join("、")],
    ["项目状态", project.status],
    ["收录论文", project.paperCount == null ? "" : `${project.paperCount} 篇`],
  ];

  return (
    <Link
      href={`/knowledge/nsfc-projects/${encodeURIComponent(project.awardNumber)}${detailQuery}`}
      className="group grid h-full gap-4 rounded-xl border border-line bg-card p-4 transition-colors hover:border-primary/40 focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-primary sm:p-5 @min-[38rem]:grid-cols-[minmax(0,1fr)_minmax(13rem,0.46fr)] @min-[38rem]:gap-6"
    >
      <div className="min-w-0 space-y-2.5">
        <div className="flex items-start justify-between gap-3">
          <h2 className="min-w-0 break-words text-base font-semibold leading-snug text-ink group-hover:text-primary">
            {project.name}
          </h2>
          <ArrowUpRight size={16} className="mt-0.5 shrink-0 text-faint group-hover:text-primary" aria-hidden="true" />
        </div>
        {project.program && <span className="inline-flex rounded-md bg-primary-soft px-2 py-1 text-xs font-semibold text-primary">{project.program}</span>}
        <dl className="flex flex-wrap gap-x-4 gap-y-1 text-xs">
          {metadata.map(([label, value]) => (
            <div key={label} className="flex min-w-0 flex-wrap gap-x-1.5">
              <dt className="text-muted">{label}</dt>
              <dd className={`break-words font-medium text-ink-2 ${label === "批准号" ? "font-mono tabular-nums" : ""}`}>{value}</dd>
            </div>
          ))}
        </dl>
        {project.summary && <p className="line-clamp-2 text-sm leading-relaxed text-muted">{project.summary}</p>}
      </div>
      <dl className="grid min-w-0 grid-cols-2 content-start gap-x-4 gap-y-2 border-t border-line pt-3 text-xs @min-[38rem]:grid-cols-1 @min-[38rem]:border-l @min-[38rem]:border-t-0 @min-[38rem]:pl-5 @min-[38rem]:pt-0">
        {facts.map(([label, value]) => value && (
          <div key={label} className="grid min-w-0 gap-0.5 @min-[38rem]:grid-cols-[4rem_minmax(0,1fr)] @min-[38rem]:gap-2">
            <dt className="text-muted">{label}</dt>
            <dd className={`break-words text-ink-2 ${label === "项目负责人" ? "font-semibold" : "font-medium"}`}>{value}</dd>
          </div>
        ))}
      </dl>
    </Link>
  );
}

export function NsfcProjectDirectory() {
  const router = useRouter();
  const params = useSearchParams();
  const query = (params.get("projectQuery") ?? "").slice(0, 200).trim();
  const keyword = (params.get("keyword") ?? "").slice(0, 200).trim();
  const detailParams = new URLSearchParams();
  if (query) detailParams.set("q", query);
  if (keyword) detailParams.set("keyword", keyword);
  const detailQuery = detailParams.size ? `?${detailParams}` : "";
  const loadMoreRef = useRef<HTMLDivElement>(null);
  const {
    data, isPending, isError, isFetching, isFetchingNextPage,
    isFetchNextPageError, hasNextPage, fetchNextPage, refetch,
  } = useInfiniteQuery({
    queryKey: ["knowledge", "projects", query, keyword],
    initialPageParam: 0,
    queryFn: ({ signal, pageParam }) => searchNsfcProjects(query, pageSize, pageParam, keyword, signal),
    getNextPageParam: (lastPage, _pages, offset) => {
      const nextOffset = offset + lastPage.items.length;
      return lastPage.items.length > 0 && nextOffset < lastPage.total ? nextOffset : undefined;
    },
    staleTime: 5 * 60_000,
    gcTime: 10 * 60_000,
    refetchOnWindowFocus: false,
    refetchOnReconnect: false,
    retry: false,
  });
  const projects = new Map(
    data?.pages.flatMap((page) => page.items.map((project) => [project.awardNumber, project] as const)),
  );

  useEffect(() => {
    const target = loadMoreRef.current;
    if (!target || !hasNextPage || isFetching || isFetchNextPageError || !window.IntersectionObserver) return;
    const observer = new IntersectionObserver(([entry]) => {
      if (entry?.isIntersecting) void fetchNextPage({ cancelRefetch: false });
    }, { rootMargin: "0px 0px 240px" });
    observer.observe(target);
    return () => observer.disconnect();
  }, [fetchNextPage, hasNextPage, isFetching, isFetchNextPageError]);

  return (
    <div className="space-y-5">
      <form
        role="search"
        key={query}
        className="flex gap-2"
        onSubmit={(event) => {
          event.preventDefault();
          const value = String(new FormData(event.currentTarget).get("q") ?? "").trim();
          router.push(nsfcDirectoryHref(value, keyword));
        }}
      >
        <input
          type="search"
          name="q"
          aria-label="搜索国自然项目"
          placeholder="批准号、项目名、关键词、负责人或机构"
          defaultValue={query}
          maxLength={200}
          className="min-w-0 flex-1 rounded-lg border border-line bg-background px-4 py-2.5 text-sm text-ink"
        />
        <button className="inline-flex items-center gap-2 rounded-lg bg-primary px-4 py-2 text-sm font-medium text-primary-foreground">
          <Search size={16} aria-hidden="true" /> 搜索
        </button>
      </form>
      {keyword && (
        <div className="flex flex-wrap items-center gap-2 text-sm">
          <span className="text-muted">研究关键词</span>
          <Link
            href={nsfcDirectoryHref(query)}
            aria-label={`移除研究关键词筛选：${keyword}`}
            className="inline-flex max-w-full items-center gap-2 rounded-full bg-primary-soft px-3 py-1.5 text-primary hover:underline"
          >
            <span className="min-w-0 break-words">{keyword}</span>
            <X size={14} className="shrink-0" aria-hidden="true" />
          </Link>
        </div>
      )}
      {isPending && <p role="status" className="text-sm text-muted">正在加载项目…</p>}
      {isError && !data && (
        <p role="alert" className="text-sm text-muted">
          项目加载失败。 <button onClick={() => void refetch()} className="text-primary underline">重试</button>
        </p>
      )}
      {data && (
        <section aria-label="项目结果" className="space-y-3">
          <p className="text-sm text-muted">
            {data.pages.at(-1)?.total} 个项目
          </p>
          {projects.size === 0 && (
            <p className="rounded-xl border border-line p-5 text-sm text-muted">
              没有找到匹配的项目。{" "}
              {(query || keyword) && <Link href={nsfcDirectoryHref()} className="text-primary underline">查看全部</Link>}
            </p>
          )}
          <ul className="@container space-y-2.5">
            {[...projects.values()].map((project) => (
              <li key={project.awardNumber} id={`project-${project.awardNumber}`}>
                <ProjectCard project={project} detailQuery={detailQuery} />
              </li>
            ))}
          </ul>
          {hasNextPage && (
            <div ref={loadMoreRef} className="flex min-h-8 items-center justify-center text-sm" aria-live="polite">
              {isFetchingNextPage ? <span className="text-muted">正在加载更多项目…</span> : (
                <button type="button" disabled={isFetching} onClick={() => void fetchNextPage({ cancelRefetch: false })} className="text-primary underline disabled:opacity-50">
                  {isFetchNextPageError ? "加载失败，点击重试" : "加载更多项目"}
                </button>
              )}
            </div>
          )}
        </section>
      )}
    </div>
  );
}
