"use client";

import { useEffect, useState } from "react";
import Link from "next/link";
import { useSearchParams } from "next/navigation";
import { ArrowLeft, ChevronRight, Search, SlidersHorizontal, X } from "lucide-react";
import { ProjectCard } from "../nsfc-projects/ProjectCard";
import snapshot from "./preview-sources.json";

type Card = {
  title: string; path: string[]; award?: string; year?: number; institution?: string; startDate?: string;
  summary?: string; principalInvestigators?: string[]; status?: string; paperCount?: number;
};
type Source = { source: string; cards: Card[]; paths?: string[][] };
const sources: Source[] = snapshot;
const rowLabels: Record<string, readonly string[]> = {
  "国家自然科学基金": ["项目系列", "项目类型"],
  "科技部项目": ["主管部门", "项目计划", "专项"],
  "高校自主科研支持": ["高校", "资助类别", "项目类型"],
  "博士后支持": ["资助机构", "资助类型"],
  "中国科学院": ["资助机构", "资助类别", "项目类型"],
  "行业主管部门": ["主管部门", "资助类别", "项目类型"],
  "平台，人才及转化支持": ["资助平台", "资助类别", "项目类型"],
  "地方基金": ["主管部门", "资助计划", "专项"],
};
const begins = (path: string[], prefix: string[]) => prefix.every((value, index) => path[index] === value);
const activeStyle = "bg-primary-soft font-semibold text-primary";
const quietStyle = "text-ink-2 hover:bg-primary-soft";

export function FundingIndexDemo() {
  const params = useSearchParams();
  const source = sources.find(item => item.source === params.get("source")) ?? sources[0];
  const paths = source.paths ?? source.cards.map(card => card.path);
  const requested = params.getAll("category");
  const selected = paths.some(path => begins(path, requested)) ? requested : [];
  const urlQuery = params.get("keyword") ?? "";
  const [draft, setDraft] = useState({ base: urlQuery, value: urlQuery });
  const [composing, setComposing] = useState(false);
  const query = draft.base === urlQuery ? draft.value : urlQuery;

  useEffect(() => {
    if (composing || query === urlQuery) return;
    const timeout = window.setTimeout(() => {
      const next = new URLSearchParams(window.location.search);
      if ((next.get("keyword") ?? "") !== urlQuery) return;
      if (query) next.set("keyword", query);
      else next.delete("keyword");
      window.history.replaceState(null, "", next.size ? "?" + next : window.location.pathname);
    }, 300);
    return () => window.clearTimeout(timeout);
  }, [composing, query, urlQuery]);
  const startYear = params.get("startYear") ?? "";
  const status = params.get("status") ?? "";
  const scopedCards = source.cards.filter(card => begins(card.path, selected));
  const years = [...new Set([...scopedCards.flatMap(card => card.startDate ? [card.startDate.slice(0, 4)] : []), ...(startYear ? [startYear] : [])])].sort().reverse();
  const statuses = [...new Set([...scopedCards.flatMap(card => card.status ? [card.status] : []), ...(status ? [status] : [])])];
  const hasProjectFilters = years.length > 0 || statuses.length > 0;
  const panelOpen = params.get("sidebar") !== "closed";
  const term = query.trim().toLocaleLowerCase();

  function selectionParams(nextSource: Source, path: string[], keyword = query, open = panelOpen, year = startYear, projectStatus = status) {
    const next = new URLSearchParams({ source: nextSource.source });
    for (const label of path) next.append("category", label);
    if (keyword) next.set("keyword", keyword);
    if (nextSource === source) {
      if (year) next.set("startYear", year);
      if (projectStatus) next.set("status", projectStatus);
    }
    if (!open) next.set("sidebar", "closed");
    return next;
  }

  function select(nextSource: Source, path: string[], keyword = query, open = panelOpen) {
    window.history.replaceState(null, "", "?" + selectionParams(nextSource, path, keyword, open));
  }

  function setProjectFilters(year: string, projectStatus: string) {
    const next = selectionParams(source, selected, query, panelOpen, year, projectStatus);
    window.history.replaceState(null, "", "?" + next);
  }

  function clearFilters() {
    const next = selectionParams(source, [], query, panelOpen, "", "");
    window.history.replaceState(null, "", "?" + next);
  }

  const matched = scopedCards.filter(card => (!startYear || card.startDate?.startsWith(startYear + "-"))
    && (!status || card.status === status)
    && [
    card.title, card.award, card.institution, ...(card.principalInvestigators ?? []),
  ].some(field => field?.toLocaleLowerCase().includes(term)));
  const cards = Array.from(new Map(matched.map(card => [card.award ?? card.title, card])).values());

  const children = (path: string[]) => [...new Set(paths.filter(item => begins(item, path))
    .map(item => item[path.length]).filter(Boolean))];

  const detail = selectionParams(source, selected);
  detail.set("from", "funding-preview");

  const projectFilters = hasProjectFilters ? (
    <div className="flex flex-wrap items-end gap-x-3 gap-y-2 border-t border-line px-3 py-2.5 text-sm">
      <label className="flex flex-wrap items-center gap-2">
        <span>项目开始年份</span>
        <select value={startYear} onChange={event => setProjectFilters(event.target.value, status)}
          disabled={!years.length} className="rounded-md border border-line bg-background px-2 py-1">
          <option value="">不限</option>
          {years.map(year => <option key={year}>{year}</option>)}
        </select>
      </label>
      <label className="flex flex-wrap items-center gap-2">
        <span>项目状态</span>
        <select value={status} onChange={event => setProjectFilters(startYear, event.target.value)}
          disabled={!statuses.length} className="rounded-md border border-line bg-background px-2 py-1">
          <option value="">不限</option>
          {statuses.map(value => <option key={value}>{value}</option>)}
        </select>
      </label>
    </div>
  ) : null;

  return <main className="mx-auto w-full min-w-0 max-w-6xl space-y-4 px-4 py-6 text-ink sm:px-6">
    <Link href="/knowledge/funding" className="inline-flex items-center gap-1 text-sm text-muted hover:text-primary">
      <ArrowLeft size={14} aria-hidden="true" /> 项目基金库
    </Link>
    <h1 className="text-2xl font-bold sm:text-3xl">基金索引</h1>
    <div className="relative">
      <Search size={17} aria-hidden="true" className="pointer-events-none absolute left-3 top-3 text-muted" />
      <input type="search" aria-label="在当前分类搜索" value={query} maxLength={100}
        onChange={event => setDraft({ base: urlQuery, value: event.target.value })}
        onCompositionStart={() => setComposing(true)}
        onCompositionEnd={event => {
          setDraft({ base: urlQuery, value: event.currentTarget.value });
          setComposing(false);
        }}
        placeholder="在当前范围内搜索项目名称、批准号或负责人"
        className="h-11 w-full rounded-xl border border-line bg-card pl-10 pr-3 text-sm focus-visible:outline-2 focus-visible:outline-primary" />
    </div>
    <nav aria-label="资助来源" className="grid grid-cols-2 gap-1 rounded-xl border border-line bg-card p-1.5 sm:grid-cols-4 xl:flex xl:flex-wrap">
      {sources.map(item => <button key={item.source} type="button" aria-pressed={item === source}
        onClick={() => select(item, [])}
        className={`rounded-md px-2.5 py-2 text-sm xl:grow ${item === source ? "bg-primary font-semibold text-primary-foreground" : quietStyle}`}>
        {item.source}
      </button>)}
    </nav>
    <section aria-label="项目结果" className="min-w-0 space-y-3">
      <div className="rounded-lg border border-line bg-card">
        <div className="flex flex-wrap items-center gap-2 px-3 py-2 text-sm">
          <button type="button" onClick={() => select(source, selected, query, !panelOpen)} aria-expanded={panelOpen}
            aria-controls="index-filters"
            className="inline-flex items-center gap-1 rounded-md border border-line px-2 py-1 text-primary"><SlidersHorizontal size={15} />{panelOpen ? "收起筛选" : "展开筛选"}</button>
          <span className="text-muted">当前范围</span>
          <button type="button" onClick={() => select(source, [])} className="text-primary">{source.source}</button>
          {selected.map((label, index) => <span key={index} className="inline-flex items-center gap-1">
            <ChevronRight size={13} aria-hidden="true" className="text-muted" />
            <button type="button" onClick={() => select(source, selected.slice(0, index + 1))} className="font-medium text-primary">{label}</button>
          </span>)}
          {startYear && <span className="text-muted">{startYear} 年开始</span>}
          {status && <span className="text-muted">{status}</span>}
          {(selected.length > 0 || startYear || status) && (
            <button type="button" onClick={clearFilters} aria-label="清除分类、年份和状态" title="清除筛选"
              className="rounded-md p-1.5 text-primary hover:bg-primary-soft"><X size={16} aria-hidden="true" /></button>
          )}
          <span aria-live="polite" className="ml-auto text-xs text-muted">{cards.length} 个目录样例</span>
        </div>
        <div id="index-filters" hidden={!panelOpen}>
            <div aria-label="逐级分类" className="space-y-2 border-t border-line px-3 py-2.5">
              {Array.from({ length: selected.length + 1 }, (_, depth) => {
                const parent = selected.slice(0, depth);
                const choices = children(parent);
                if (!choices.length) return null;
                return <div key={depth} className="flex flex-wrap items-center gap-1.5">
                  <span className="mr-1 min-w-16 text-xs text-muted">{rowLabels[source.source]?.[depth] ?? "资助分类"}</span>
                  <button type="button" aria-pressed={selected.length === depth}
                    onClick={() => select(source, parent)}
                    className={`rounded-md px-2.5 py-1.5 text-sm ${selected.length === depth ? activeStyle : quietStyle}`}>全部</button>
                  {choices.map(label => <button key={label} type="button" aria-pressed={selected[depth] === label}
                    onClick={() => select(source, [...parent, label])}
                    className={`rounded-md px-2.5 py-1.5 text-sm ${selected[depth] === label ? activeStyle : quietStyle}`}>{label}</button>)}
                </div>;
              })}
            </div>
            {projectFilters}
        </div>
      </div>
      <div className="@container space-y-2.5">
        {cards.map(card => <article key={card.award ?? card.title} id={card.award ? "project-" + card.award : undefined}>
          <ProjectCard heading="h2" detailQuery={"?" + detail} project={{
            name: card.title, program: card.path.at(-1), awardNumber: card.award, awardYear: card.year, startDate: card.startDate,
            institutions: card.institution ? [card.institution] : [], summary: card.summary,
            principalInvestigators: card.principalInvestigators, status: card.status, paperCount: card.paperCount,
          }} />
        </article>)}
        {cards.length === 0 && <p className="rounded-xl border border-line bg-card p-5 text-sm text-muted">当前范围内暂无匹配的目录样例。</p>}
      </div>
    </section>
  </main>;
}
