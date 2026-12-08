"use client";

import { useRef, useState } from "react";
import Link from "next/link";
import { useSearchParams } from "next/navigation";
import { ArrowLeft, ChevronRight, PanelLeftClose, Search, SlidersHorizontal, X } from "lucide-react";
import { ProjectCard } from "../nsfc-projects/ProjectCard";
import snapshot from "./preview-sources.json";

const base = "/knowledge/funding/index-preview";
const layouts = { tree: "侧栏树", steps: "逐级选项", drawer: "筛选面板" };
type Layout = keyof typeof layouts;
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

export function FundingIndexDemo({ layout }: { layout: Layout }) {
  const params = useSearchParams();
  const source = sources.find(item => item.source === params.get("source")) ?? sources[0];
  const paths = source.paths ?? source.cards.map(card => card.path);
  const requested = params.getAll("category");
  const selected = paths.some(path => begins(path, requested)) ? requested : [];
  const query = params.get("keyword") ?? "";
  const startYear = params.get("startYear") ?? "";
  const status = params.get("status") ?? "";
  const scopedCards = source.cards.filter(card => begins(card.path, selected));
  const years = [...new Set([...scopedCards.flatMap(card => card.startDate ? [card.startDate.slice(0, 4)] : []), ...(startYear ? [startYear] : [])])].sort().reverse();
  const statuses = [...new Set([...scopedCards.flatMap(card => card.status ? [card.status] : []), ...(status ? [status] : [])])];
  const hasProjectFilters = years.length > 0 || statuses.length > 0;
  const [panelOpen, setPanelOpen] = useState(layout !== "drawer" && params.get("sidebar") !== "closed");
  const drawer = useRef<HTMLDialogElement>(null);
  const term = query.trim().toLocaleLowerCase();

  function selectionParams(nextSource: Source, path: string[], keyword = query, open = panelOpen, year = startYear, projectStatus = status) {
    const next = new URLSearchParams({ source: nextSource.source });
    for (const label of path) next.append("category", label);
    if (keyword) next.set("keyword", keyword);
    if (nextSource === source) {
      if (year) next.set("startYear", year);
      if (projectStatus) next.set("status", projectStatus);
    }
    if (!open && layout !== "drawer") next.set("sidebar", "closed");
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

  function tree(path: string[] = []) {
    return <ul className="space-y-0.5">
      {children(path).map(label => {
        const next = [...path, label];
        const active = begins(selected, next);
        const hasChildren = children(next).length > 0;
        return <li key={label}>
          <button type="button" aria-pressed={active && selected.length === next.length}
            onClick={() => select(source, next)}
            className={`flex w-full items-center justify-between gap-2 rounded-md px-2.5 py-2 text-left text-sm ${active ? activeStyle : quietStyle}`}>
            {label}{hasChildren && <ChevronRight size={14} aria-hidden="true" className={active ? "shrink-0 rotate-90" : "shrink-0"} />}
          </button>
          {active && hasChildren && <div className="my-1 ml-3 border-l border-line pl-1.5">{tree(next)}</div>}
        </li>;
      })}
    </ul>;
  }

  function togglePanel() {
    if (layout === "drawer") {
      if (drawer.current?.open) drawer.current.close();
      else {
        drawer.current?.showModal();
        setPanelOpen(true);
      }
      return;
    }
    setPanelOpen(!panelOpen);
    select(source, selected, query, !panelOpen);
  }

  const detail = selectionParams(source, selected);
  detail.set("from", "funding-preview");
  detail.set("indexLayout", layout);
  const filters = (
    <>
      <button type="button" aria-pressed={!selected.length} onClick={() => select(source, [])}
        className={`mb-1 w-full rounded-md px-2.5 py-2 text-left text-sm ${selected.length ? quietStyle : activeStyle}`}>全部项目</button>
      {tree()}
    </>
  );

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
    <div className="flex flex-wrap items-center justify-between gap-3">
      <Link href="/knowledge/funding" className="inline-flex items-center gap-1 text-sm text-muted hover:text-primary">
        <ArrowLeft size={14} aria-hidden="true" /> 项目基金库
      </Link>
      <nav aria-label="筛选布局对比" className="flex flex-wrap gap-1 rounded-lg border border-line bg-card p-1">
        {Object.entries(layouts).map(([name, label]) => {
          const routeParams = selectionParams(source, selected, query, true);
          return <Link key={name} href={`${base}/${name}?${routeParams}`} aria-current={layout === name ? "page" : undefined}
            className={`rounded-md px-2.5 py-1.5 text-sm ${layout === name ? activeStyle : quietStyle}`}>{label}</Link>;
        })}
      </nav>
    </div>
    <h1 className="text-2xl font-bold sm:text-3xl">基金索引</h1>
    <div className="relative">
      <Search size={17} aria-hidden="true" className="pointer-events-none absolute left-3 top-3 text-muted" />
      <input type="search" aria-label="在当前分类搜索" value={query} maxLength={100}
        onChange={event => select(source, selected, event.target.value)}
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
    <div className={layout === "tree" && panelOpen ? "grid items-start gap-4 md:grid-cols-[14rem_minmax(0,1fr)]" : ""}>
      {layout === "tree" && panelOpen && <aside id="index-tree" aria-label="基金分类" className="rounded-xl border border-line bg-card p-2 md:sticky md:top-4">
        <div className="mb-2 flex items-center justify-between border-b border-line px-2 pb-2 text-sm font-semibold">
          分类筛选 <button type="button" onClick={togglePanel} aria-label="收起分类" className="p-1 text-muted hover:text-primary"><PanelLeftClose size={16} /></button>
        </div>
        {filters}
      </aside>}
      <section aria-label="项目结果" className="min-w-0 space-y-3">
        <div className="rounded-lg border border-line bg-card">
          <div className="flex flex-wrap items-center gap-2 px-3 py-2 text-sm">
            {(layout !== "tree" || !panelOpen) && <button type="button" onClick={togglePanel} aria-expanded={panelOpen}
              aria-controls={layout === "steps" ? "index-steps" : layout === "drawer" ? "index-drawer" : "index-tree"}
              className="inline-flex items-center gap-1 rounded-md border border-line px-2 py-1 text-primary"><SlidersHorizontal size={15} />{panelOpen ? "收起筛选" : "展开筛选"}</button>}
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
          {layout === "steps" && panelOpen && (
            <div>
              <div aria-label="逐级分类" id="index-steps" className="space-y-2 border-t border-line px-3 py-2.5">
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
          )}
          {layout === "tree" && panelOpen && projectFilters}
        </div>
        {layout === "drawer" && <dialog id="index-drawer" ref={drawer} aria-labelledby="drawer-title" onClose={() => setPanelOpen(false)}
          className="fixed inset-y-0 right-0 left-auto m-0 h-dvh max-h-none w-80 max-w-full overflow-auto border-l border-line bg-card p-4 text-ink shadow-xl backdrop:bg-black/35">
          <div className="mb-2 flex items-center justify-between border-b border-line px-2 pb-2 text-sm font-semibold">
            <h2 id="drawer-title">分类筛选</h2>
            <button type="button" onClick={togglePanel} className="text-primary">收起面板</button>
          </div>
          {filters}
          {projectFilters}
          <button type="button" onClick={togglePanel} className="mt-4 w-full rounded-md bg-primary px-3 py-2 text-sm text-primary-foreground">
            查看 {cards.length} 个目录样例
          </button>
        </dialog>}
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
    </div>
  </main>;
}
