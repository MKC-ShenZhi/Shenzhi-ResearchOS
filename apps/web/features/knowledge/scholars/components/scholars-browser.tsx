"use client";

import { useState, type FormEvent } from "react";
import { useQuery } from "@tanstack/react-query";
import { useRouter, useSearchParams } from "next/navigation";
import { ArrowLeft, ArrowRight, ChevronDown, Filter, Info, RotateCcw, Search, X } from "lucide-react";
import { Button } from "@/components/ui/button";
import { useCurrentInternalPath } from "@/hooks/use-current-internal-path";
import { useClearSearchRestoration } from "@/hooks/use-search-restoration";
import { knowledgeQueryRetry } from "../../retry";
import { useScholarProvider } from "../provider";
import { ScholarCard } from "./scholar-card";
import { DemoBadge, ScholarError, ScholarLoading } from "./profile-parts";

const PAGE_SIZE_OPTIONS = [6, 12, 20, 40] as const;
const DEFAULT_PAGE_SIZE = 20;
const MAX_PAGE = 100_000;
const FILTER_PLACEHOLDERS = ["研究主题", "所属机构", "指标排序"];

function positiveInt(value: string | null, fallback: number, max = MAX_PAGE) {
  const parsed = Number(value);
  return Number.isSafeInteger(parsed) && parsed >= 1 ? Math.min(parsed, max) : fallback;
}

export function ScholarsBrowser() {
  const router = useRouter();
  const clearRestoration = useClearSearchRestoration("/knowledge/scholars");
  const searchParams = useSearchParams();
  const committedQuery = searchParams.get("q")?.trim() ?? "";
  const page = positiveInt(searchParams.get("page"), 1);
  const pageSize = positiveInt(searchParams.get("pageSize"), DEFAULT_PAGE_SIZE, 40);
  const offset = (page - 1) * pageSize;
  const returnTo = useCurrentInternalPath();
  const provider = useScholarProvider();
  const [draft, setDraft] = useState({ source: committedQuery, value: committedQuery });
  const query = draft.source === committedQuery ? draft.value : committedQuery;
  const canLoad = Boolean(committedQuery || provider.supportsBrowse);

  const { data, isPending, isError, isFetching, refetch } = useQuery({
    queryKey: ["scholars-v2", provider.cacheKey, "browse", committedQuery, page, pageSize],
    enabled: canLoad,
    retry: knowledgeQueryRetry,
    staleTime: 120_000,
    queryFn: ({ signal }) => provider.search(committedQuery, signal, { limit: pageSize, offset }),
  });

  const scholars = [...new Map((data?.items ?? []).map((scholar) => [scholar.scholar_id, scholar])).values()];
  const total = data?.total ?? null;
  const pageCount = total == null ? null : Math.max(1, Math.ceil(total / pageSize));
  const pageNumbers = pageCount == null ? [page] : Array.from(new Set(
    [1, page - 1, page, page + 1, pageCount].filter((item) => item >= 1 && item <= pageCount),
  )).sort((a, b) => a - b);

  function navigate({ q = committedQuery, nextPage = 1, nextPageSize = pageSize } = {}) {
    const next = new URLSearchParams();
    const theme = searchParams.get("theme");
    if (theme) next.set("theme", theme);
    const normalized = q.trim();
    if (normalized) next.set("q", normalized);
    if (nextPage > 1) next.set("page", String(nextPage));
    if (nextPageSize !== DEFAULT_PAGE_SIZE) next.set("pageSize", String(nextPageSize));
    if (!normalized) clearRestoration();
    const serialized = next.toString();
    router.push(`/knowledge/scholars${serialized ? `?${serialized}` : ""}`, { scroll: false });
    setDraft({ source: normalized, value: normalized });
  }

  function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    navigate({ q: query, nextPage: 1 });
  }

  function clear() {
    setDraft({ source: committedQuery, value: "" });
    navigate({ q: "", nextPage: 1 });
  }

  return (
    <div className="mx-auto w-full min-w-0 max-w-[1240px] overflow-x-clip px-5 py-7 sm:px-8 lg:py-8 xl:px-10">
      <div className="mx-auto w-full max-w-[1160px]">
      <header className="flex flex-wrap items-end justify-between gap-4">
        <div>
          <div className="flex flex-wrap items-baseline gap-x-4 gap-y-1">
            <h1 className="text-3xl font-semibold tracking-tight text-ink sm:text-[38px] sm:leading-tight">学者库</h1>
            <span className="text-[11px] font-medium uppercase tracking-[0.18em] text-muted sm:text-xs">Researchers</span>
          </div>
          <p className="mt-1.5 text-sm leading-6 text-muted sm:text-base">从学者出发，了解研究与成果。</p>
        </div>
        {provider.isDemo ? <DemoBadge /> : null}
      </header>

      <form onSubmit={submit} role="search" className="mt-5 flex min-h-14 items-center gap-2 rounded-xl border border-line bg-card p-1.5 shadow-sm transition-colors focus-within:border-primary/40 focus-within:ring-2 focus-within:ring-primary/10 sm:gap-3 sm:p-2">
        <Search aria-hidden="true" className="ml-2 size-5 shrink-0 text-muted sm:ml-3" />
        <label className="min-w-0 flex-1">
          <span className="sr-only">搜索学者姓名或 author ID 片段</span>
          <input type="search" maxLength={200} value={query} onChange={(event) => setDraft({ source: committedQuery, value: event.target.value })} placeholder="搜索姓名或 author ID 片段" className="h-10 w-full min-w-0 bg-transparent text-sm text-ink outline-none placeholder:text-faint sm:text-base [&::-webkit-search-cancel-button]:hidden" />
        </label>
        <Button type="submit" disabled={!query.trim()} className="h-10 shrink-0 rounded-lg px-4 sm:px-7">搜索</Button>
        <Button type="button" variant="outline" disabled={!query && !committedQuery} onClick={clear} aria-label="清空搜索" className="h-10 shrink-0 px-2 sm:hidden"><X aria-hidden="true" className="size-4" /></Button>
        <Button type="button" variant="outline" disabled={!query && !committedQuery} onClick={clear} className="hidden h-10 shrink-0 gap-2 px-4 sm:inline-flex"><X aria-hidden="true" className="size-4" />清空</Button>
      </form>

      <section aria-label="筛选学者" className="mt-3 rounded-xl border border-line bg-card/75 p-2.5 shadow-sm sm:p-3">
        <div className="flex min-w-0 items-center gap-2 overflow-x-auto pb-1 [scrollbar-width:thin]">
          {FILTER_PLACEHOLDERS.map((label, index) => (
            <button key={label} type="button" disabled aria-label={`${label}筛选暂不可用`} title="当前学者接口未提供此筛选条件" className="inline-flex h-10 shrink-0 cursor-not-allowed items-center gap-2 rounded-lg border border-line bg-surface/80 px-3 text-sm text-muted opacity-75 sm:px-4">
              {index === 0 ? <Filter aria-hidden="true" className="size-4" /> : null}
              {label}{index === FILTER_PLACEHOLDERS.length - 1 ? <span className="font-semibold text-primary">总引用次数</span> : null}
              <ChevronDown aria-hidden="true" className="size-4 text-faint" />
              <span className="sr-only">暂不可用</span>
            </button>
          ))}
          <span className="mx-1 hidden h-7 w-px shrink-0 bg-line sm:block" />
          <Button type="button" variant="ghost" disabled={!committedQuery} onClick={clear} className="h-10 shrink-0 gap-2 px-3 text-primary sm:px-4"><RotateCcw aria-hidden="true" className="size-4" />重置筛选</Button>
        </div>
        <p className="mt-1 flex items-center gap-1.5 px-1 text-[11px] leading-5 text-muted"><Info aria-hidden="true" className="size-3.5 shrink-0" />筛选条件暂为展示占位；当前可用真实条件为姓名 / author ID 搜索及分页。</p>
      </section>

      <div className="mb-4 mt-6 flex flex-wrap items-center justify-between gap-3 border-b border-line pb-3 sm:mb-5 sm:mt-7">
        <h2 className="text-base font-semibold text-ink sm:text-lg">
          {committedQuery ? "搜索结果" : provider.supportsBrowse ? "学者列表" : "搜索学者"}
          {total != null ? <span aria-live="polite" className="ml-2 text-sm font-medium text-primary">共 {total.toLocaleString("zh-CN")} 位学者</span> : null}
        </h2>
        <p className="inline-flex items-center gap-1.5 rounded-full bg-primary-soft/60 px-3 py-1.5 text-xs text-primary"><Info aria-hidden="true" className="size-3.5" />数据来源：{provider.isDemo ? "演示数据" : "深知知识底座（部分字段可能缺失）"}</p>
      </div>

      {!canLoad ? (
        <div role="status" className="rounded-2xl border border-dashed border-line p-12 text-center text-sm text-muted">当前数据源暂不支持无关键词浏览，请输入学者姓名或 author ID 片段进行搜索。</div>
      ) : isPending && !data ? (
        <ScholarLoading cards />
      ) : isError && !data ? (
        <ScholarError onRetry={() => void refetch()} />
      ) : scholars.length === 0 ? (
        <div className="rounded-2xl border border-dashed border-line bg-card/60 px-5 py-16 text-center">
          <Search className="mx-auto size-7 text-faint" />
          <p className="mt-4 break-words text-sm font-medium text-ink">{committedQuery ? `未找到与「${committedQuery}」匹配的学者` : "暂无可浏览的学者"}</p>
          {committedQuery ? <p className="mt-2 text-sm text-muted">试试姓名的其他写法，或核对 author ID 片段。</p> : null}
          {committedQuery ? <Button variant="outline" className="mt-5" onClick={clear}>清空搜索</Button> : null}
        </div>
      ) : (
        <div className="@container/scholars mx-auto w-full max-w-[1160px]">
          <div className="grid items-stretch gap-4 @min-[880px]/scholars:grid-cols-2 xl:gap-5">
            {scholars.map((scholar) => <ScholarCard key={scholar.scholar_id} scholar={scholar} returnTo={returnTo} />)}
          </div>
        </div>
      )}

      {canLoad && data ? (
        <footer className="mt-6 flex flex-col gap-4 border-t border-line pt-4 sm:flex-row sm:items-center sm:justify-between">
          <label className="flex items-center gap-2 text-sm text-muted">每页显示
            <span className="relative inline-flex items-center">
              <select aria-label="每页显示条数" value={pageSize} onChange={(event) => navigate({ nextPage: 1, nextPageSize: Number(event.target.value) })} className="h-9 appearance-none rounded-lg border border-line bg-card py-1 pl-3 pr-8 text-sm font-medium text-ink outline-none focus-visible:ring-2 focus-visible:ring-primary/20">
                {PAGE_SIZE_OPTIONS.map((size) => <option key={size} value={size}>{size} 条</option>)}
              </select><ChevronDown aria-hidden="true" className="pointer-events-none absolute right-2 size-4 text-muted" />
            </span>
          </label>
          <nav aria-label="学者列表分页" className="flex flex-wrap items-center justify-center gap-1.5">
            <Button variant="outline" size="icon" aria-label="上一页" disabled={page <= 1 || isFetching} onClick={() => navigate({ nextPage: page - 1 })}><ArrowLeft aria-hidden="true" className="size-4" /></Button>
            {pageNumbers.map((number, index) => (
              <span key={number} className="inline-flex items-center gap-1.5">
                {index > 0 && pageNumbers[index - 1] < number - 1 ? <span aria-hidden="true" className="px-1 text-muted">…</span> : null}
                <Button variant={number === page ? "default" : "outline"} aria-current={number === page ? "page" : undefined} aria-label={`第 ${number} 页`} disabled={isFetching} onClick={() => navigate({ nextPage: number })} className="size-9 min-w-9 px-0">{number}</Button>
              </span>
            ))}
            {pageCount == null ? <span className="px-1 text-muted">…</span> : null}
            <Button variant="outline" size="icon" aria-label="下一页" disabled={!data.has_more || (pageCount != null && page >= pageCount) || isFetching} onClick={() => navigate({ nextPage: page + 1 })}><ArrowRight aria-hidden="true" className="size-4" /></Button>
          </nav>
        </footer>
      ) : null}

      <p className="mt-5 text-center text-xs leading-6 text-muted">
        {provider.isDemo ? "人物、机构与学术统计均为虚构演示内容，未经知识底座验证。" : "数据来自知识底座；检索按姓名或 author ID 片段匹配，请核对学者身份。未提供字段显示暂无数据。"}
      </p>
      </div>
    </div>
  );
}
