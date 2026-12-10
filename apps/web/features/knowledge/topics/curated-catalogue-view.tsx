"use client";

import Link from "next/link";
import { Map as MapIcon, ChevronRight, ListTree, X, ChevronsUp, ChevronsDown, FileText } from "lucide-react";
import { useMemo, useState, useEffect, useLayoutEffect, useRef, useId } from "react";
import { useRouter, useSearchParams } from "next/navigation";
import { useCurrentInternalPath } from "@/hooks/use-current-internal-path";
import { useClearSearchRestoration } from "@/hooks/use-search-restoration";
import { catalogueGroups, filterCatalogue, isTopic, nodeTitle, type TopicIndex, type CatalogueGroup } from "./curated-catalogue";
import { useTopicTree, mapCardTopic, mapDetailHref } from "./topic-map-data";
import { saveCatalogueBrowse, takeCatalogueBrowse, type CatalogueBrowseState } from "./catalogue-browse-state";
import { DirectoryGuide } from "./directory-guide";
import { TopicGrid } from "./topic-grid";
import { TopicSearch } from "./topic-search";
import { TopicEmptyState, TopicErrorState, TopicLoadingState } from "./topic-states";

const BATCH = 8;
const button = "rounded-lg border border-line px-3 py-2 text-sm hover:bg-chip focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-primary";

function DirectoryItem({ index, position, focus, select, returnTo }: {
  index: TopicIndex; position: string; focus: string; select: (key: string) => void; returnTo: string;
}) {
  const entry = index.positions.get(position)!;
  const onPath = index.positions.get(focus)?.path.includes(position) ?? false;
  const [expanded, setExpanded] = useState<boolean | null>(null);
  const open = expanded ?? (onPath || !entry.parent);
  const hasChildren = entry.children.length > 0;
  return <li>
    <div className={"flex items-center gap-1 rounded-lg hover:bg-chip " + (onPath && focus !== position ? "bg-primary/5 text-primary" : "")}>
      {hasChildren ? <button type="button" className="shrink-0 rounded p-1.5"
        aria-label={`${open ? "收起" : "展开"}${nodeTitle(entry.node)}`} aria-expanded={open}
        onClick={() => setExpanded(!open)}><ChevronRight size={14} className={open ? "rotate-90" : ""} /></button> : <span className="flex w-6 shrink-0 items-center justify-center text-muted">{isTopic(entry.node) ? <FileText size={14} strokeWidth={1.6} aria-hidden="true" /> : null}</span>}
      {hasChildren || !isTopic(entry.node) ?
        <button type="button" aria-current={focus === position ? "location" : undefined}
          onClick={() => { if (focus !== position) setExpanded(true); select(position); }}
          className={"min-w-0 flex-1 rounded px-1 py-2 text-left text-sm " + (focus === position ? "bg-primary/10 font-semibold text-primary" : "")}>
          {nodeTitle(entry.node)}
        </button> :
        <Link prefetch={false} className="min-w-0 flex-1 rounded px-1 py-2 text-sm"
          href={mapDetailHref(entry.node.id, position, returnTo)}>{nodeTitle(entry.node)}</Link>}
    </div>
    {hasChildren && open ? <ul className="ml-3 border-l border-line pl-2">
      {entry.children.map(key => <DirectoryItem key={key} index={index} position={key} focus={focus} select={select} returnTo={returnTo} />)}
    </ul> : null}
  </li>;
}

function CatalogueSection({ index, group, returnTo, expanded, setExpanded, restoreRow, restoring }: {
  index: TopicIndex; group: CatalogueGroup; returnTo: string; expanded: boolean; setExpanded: (value: boolean) => void;
  restoreRow?: { left: number; count: number }; restoring: boolean;
}) {
  const cardsId = useId();
  const section = useRef<HTMLElement>(null);
  function toggleExpanded() {
    const returnToHeading = expanded && (section.current?.getBoundingClientRect().top ?? 0) < 0;
    setExpanded(!expanded);
    if (returnToHeading) requestAnimationFrame(() => section.current?.scrollIntoView({ block: "start" }));
  }
  const action = `${expanded ? "收起" : "展开"}${group.title}主题`;
  return <section ref={section} data-catalogue-group={group.key} aria-label={group.title} className="scroll-mt-[calc(3.5rem+env(safe-area-inset-top))] lg:scroll-mt-0"
    style={expanded || restoring ? undefined : { contentVisibility: "auto", containIntrinsicSize: "auto 400px" }}>
    <div className={"mb-3 flex items-center justify-between gap-3 " + (expanded ? "sticky top-[calc(3.5rem+env(safe-area-inset-top))] z-10 rounded-lg border-b border-primary/15 bg-background px-2 py-2 lg:top-0" : "")}
      style={expanded ? { backgroundColor: "color-mix(in srgb, var(--color-primary) 5%, var(--color-background))" } : undefined}>
      <h2 className={"text-xl font-semibold " + (expanded ? "text-primary" : "text-ink")}>{group.title}</h2>
      <div className="flex shrink-0 items-center gap-2">
        <span className="text-sm text-muted">{group.cards.length} 个主题</span>
        <button type="button" aria-label={action} title={action} aria-expanded={expanded} aria-controls={cardsId}
          className={"rounded-lg p-2 hover:bg-chip hover:text-primary focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-primary " + (expanded ? "text-primary" : "text-muted")}
          onClick={toggleExpanded}>
          {expanded ? <ChevronsUp size={18} aria-hidden="true" /> : <ChevronsDown size={18} aria-hidden="true" />}
        </button>
      </div>
    </div>
    <div id={cardsId}>
      <TopicGrid key={restoreRow?.count ?? 6} carousel={!expanded} returnTo={returnTo} initialVisibleCount={restoreRow?.count}
        occurrences={Object.fromEntries(group.cards.map(key => [index.positions.get(key)!.node.id, key]))}
        topics={group.cards.map(key => {
          const entry = index.positions.get(key)!;
          const ancestors = entry.path.slice(0, -1).map(k => nodeTitle(index.positions.get(k)!.node));
          return mapCardTopic(entry.node, ancestors);
        })} />
    </div>
  </section>;
}

function CardFeed({ index, groups, returnTo }: { index: TopicIndex; groups: CatalogueGroup[]; returnTo: string }) {
  const [limit, setLimit] = useState(BATCH);
  const [expanded, setExpanded] = useState<Record<string, boolean>>({});
  const [restore, setRestore] = useState<CatalogueBrowseState | null>(null);
  const [restoredRows, setRestoredRows] = useState<CatalogueBrowseState["rows"]>({});
  const feed = useRef<HTMLDivElement>(null);
  const sentinel = useRef<HTMLDivElement>(null);
  // Restore geometry before paint: an effect/frame would visibly show the top first.
  /* eslint-disable react-hooks/set-state-in-effect -- Layout state must be applied synchronously before the return page paints. */
  useLayoutEffect(() => {
    try {
      const saved = takeCatalogueBrowse(window.sessionStorage, returnTo);
      if (saved) {
        setLimit(saved.limit);
        setExpanded(saved.expanded);
        setRestoredRows(saved.rows);
        setRestore(saved);
      }
    } catch { /* Restricted storage does not affect browsing. */ }
  }, [returnTo]);
  /* eslint-enable react-hooks/set-state-in-effect */
  useLayoutEffect(() => {
    const root = feed.current;
    if (!restore || !root) return;
    for (const section of root.querySelectorAll<HTMLElement>("[data-catalogue-group]")) {
      const row = restore.rows[section.dataset.catalogueGroup!];
      const carousel = section.querySelector<HTMLElement>('[aria-label="主题卡片列表，可横向滚动"]');
      if (row && carousel) carousel.scrollLeft = row.left;
    }
    window.scrollTo({ top: restore.scrollTop, behavior: "instant" });
  }, [restore]);
  function remember(event: React.MouseEvent<HTMLDivElement>) {
    if (event.defaultPrevented || event.button !== 0 || event.metaKey || event.ctrlKey || event.shiftKey || event.altKey) return;
    const link = (event.target as Element).closest<HTMLAnchorElement>("a[href]");
    if (!link || link.target === "_blank" || link.hasAttribute("download")) return;
    const url = new URL(link.href);
    const occurrence = url.searchParams.get("occurrence");
    const card = link.closest("article");
    if (url.origin !== window.location.origin || !url.pathname.startsWith("/knowledge/topics/") || !occurrence || !card) return;
    const rows: CatalogueBrowseState["rows"] = {};
    for (const section of feed.current?.querySelectorAll<HTMLElement>("[data-catalogue-group]") ?? []) {
      const carousel = section.querySelector<HTMLElement>('[aria-label="主题卡片列表，可横向滚动"]');
      if (carousel) rows[section.dataset.catalogueGroup!] = { left: carousel.scrollLeft, count: carousel.children.length };
    }
    try { saveCatalogueBrowse(window.sessionStorage, returnTo, { savedAt: Date.now(), limit, expanded,
      occurrence, scrollTop: window.scrollY, rows }); } catch { /* Storage is optional. */ }
  }
  const total = groups.length;
  const more = limit < total;
  useEffect(() => {
    if (!more || !sentinel.current || typeof IntersectionObserver === "undefined") return;
    const observer = new IntersectionObserver(entries => {
      if (entries.some(entry => entry.isIntersecting)) {
        observer.disconnect();
        setLimit(value => value + BATCH);
      }
    }, { rootMargin: "300px" });
    observer.observe(sentinel.current);
    return () => observer.disconnect();
  }, [limit, more]);
  const displayed = groups.slice(0, limit);
  return <div ref={feed} className="space-y-9" onClickCapture={remember}>
    {displayed.map(group => <CatalogueSection key={group.key} index={index} group={group} returnTo={returnTo} expanded={expanded[group.key] ?? total === 1} setExpanded={value => setExpanded(previous => ({ ...previous, [group.key]: value }))} restoreRow={restoredRows[group.key]} restoring={!!restore} />)}
    <div ref={sentinel} className="py-4 text-center">
      {more ? <button type="button" className={button} onClick={() => setLimit(value => value + BATCH)}>继续加载分类（已展示 {Math.min(limit, total)} / {total} 个分类）</button> :
        <p role="status" className="text-sm text-muted">已展示全部 {total} 个分类</p>}
    </div>
  </div>;
}

function MobileDirectory({ index, focus, select, returnTo }: {
  index: TopicIndex; focus: string; select: (key: string) => void; returnTo: string;
}) {
  const dialog = useRef<HTMLDialogElement>(null);
  const [open, setOpen] = useState(false);
  useEffect(() => {
    if (!open) return;
    const previous = document.body.style.overflow;
    document.body.style.overflow = "hidden";
    const desktop = window.matchMedia("(min-width: 1024px)");
    const closeOnDesktop = () => { if (desktop.matches) dialog.current?.close(); };
    desktop.addEventListener("change", closeOnDesktop);
    return () => {
      document.body.style.overflow = previous;
      desktop.removeEventListener("change", closeOnDesktop);
    };
  }, [open]);
  function choose(key: string) {
    dialog.current?.close();
    select(key);
  }
  return <>
    <button type="button" aria-haspopup="dialog" aria-controls="mobile-topic-directory"
      className="fixed bottom-[max(1.5rem,env(safe-area-inset-bottom))] right-4 z-40 inline-flex items-center gap-2 rounded-full border border-line bg-primary px-4 py-3 text-sm font-medium text-primary-foreground shadow-pop lg:hidden"
      onClick={() => { dialog.current?.showModal(); setOpen(true); }}>
      <ListTree size={18} />主题目录
    </button>
    <dialog ref={dialog} id="mobile-topic-directory" aria-labelledby="mobile-directory-title"
      onClose={() => setOpen(false)}
      onClick={event => { if (event.target === dialog.current) dialog.current?.close(); }}
      className="fixed inset-0 m-auto h-[min(80dvh,720px)] max-h-[85dvh] w-[min(400px,calc(100vw-2rem))] max-w-none overflow-hidden overscroll-contain rounded-2xl border border-line bg-card p-0 text-ink shadow-pop backdrop:bg-black/40">
      <div className="flex h-full flex-col">
        <div className="flex shrink-0 items-center justify-between border-b border-line px-4 py-3">
          <h2 id="mobile-directory-title" className="font-semibold">主题目录</h2>
          <button type="button" autoFocus aria-label="关闭主题目录" className="rounded-lg p-2 hover:bg-chip"
            onClick={() => dialog.current?.close()}><X size={20} /></button>
        </div>
        <div className="min-h-0 flex-1 overflow-y-auto overscroll-contain p-3">
          <button type="button" className={button + " mb-2 w-full text-left"} onClick={() => choose("")}>全部主题</button>
          <nav aria-label="选择主题分类" onClick={event => {
            if ((event.target as Element).closest("a")) dialog.current?.close();
          }}><ul>{[...index.positions].filter(([, entry]) => !entry.parent).map(([key]) =>
            <DirectoryItem key={key} index={index} position={key} focus={focus} select={choose} returnTo={returnTo} />)}</ul></nav>
        </div>
      </div>
    </dialog>
  </>;
}

export function CuratedCatalogue() {
  const tree = useTopicTree();
  const [directoryOpen, setDirectoryOpen] = useState(true);
  const router = useRouter();
  const params = useSearchParams();
  const returnTo = useCurrentInternalPath();
  const clearRestoration = useClearSearchRestoration("/knowledge/topics");
  const focus = params.get("focus") || "";
  const query = params.get("q") || "";
  const index = tree.data;
  const groups = useMemo(() => index ? catalogueGroups(index) : [], [index]);
  const visible = useMemo(() => index ? filterCatalogue(index, groups, focus, query) : [], [index, groups, focus, query]);
  const count = useMemo(() => new Set(visible.flatMap(group => group.cards.map(key => index!.positions.get(key)!.node.id))).size, [visible, index]);
  function update(values: Record<string, string>) {
    const next = new URLSearchParams(params.toString());
    next.delete("category");
    for (const [key, value] of Object.entries(values)) {
      if (value) next.set(key, value);
      else next.delete(key);
    }
    if (!next.get("focus") && !next.get("q")) clearRestoration();
    router.push("/knowledge/topics" + (next.size ? "?" + next : ""), { scroll: false });
  }
  const select = (key: string) => key && key === focus ? update({ focus: "", q: "" }) : update({ focus: key });
  const mapParams = new URLSearchParams(params.toString());
  mapParams.set("map", "1");
  return <main className="min-h-screen bg-background px-4 py-7 pb-24 sm:px-6 lg:px-8 lg:pb-7">
    <div className="mx-auto max-w-[1440px]">
      <header className="mb-6 flex items-center gap-3">
        <div className="min-w-0 flex-1"><TopicSearch value={query} onSearch={q => update({ q })} /></div>
        <Link className={button + " inline-flex shrink-0 items-center gap-2"} href={"/knowledge/topics?" + mapParams}><MapIcon size={18} />主题地图</Link>
      </header>
      {tree.isPending ? <TopicLoadingState /> : !index ? <TopicErrorState onRetry={() => void tree.refetch()} /> :
        <div className={"grid items-start gap-7 " + (directoryOpen ? "lg:grid-cols-[240px_minmax(0,1fr)]" : "grid-cols-1")}>
          <MobileDirectory index={index} focus={focus} select={select} returnTo={returnTo} />
          {directoryOpen ? <aside id="topic-directory" className="hidden rounded-2xl border border-line bg-card p-3 lg:sticky lg:top-5 lg:block lg:max-h-[85vh] lg:overflow-y-auto">
            <div className="flex items-center justify-between px-2 py-2"><h2 className="font-semibold">主题目录</h2>
              <button type="button" className="rounded px-2 py-1 text-sm text-muted hover:bg-chip" aria-expanded={true} aria-controls="topic-directory" onClick={() => setDirectoryOpen(false)}>收起目录</button></div>
              <button type="button" className={button + " my-2 w-full text-left"} onClick={() => select("")}>全部主题</button>
              <nav aria-label="主题目录"><ul>{[...index.positions].filter(([, entry]) => !entry.parent).map(([key]) =>
                <DirectoryItem key={key} index={index} position={key} focus={focus} select={select} returnTo={returnTo} />)}</ul></nav>
          </aside> : null}
          <div className="min-w-0">
            <div className="mb-6 flex flex-wrap items-center justify-between gap-2">
              <div className="flex items-center gap-3">
                {!directoryOpen ? <button type="button" className={button + " hidden lg:block"} aria-expanded={false} aria-controls="topic-directory" onClick={() => setDirectoryOpen(true)}>展开目录</button> : null}
                {!focus || !index.positions.has(focus) ? <h1 className="text-2xl font-semibold text-ink">全部主题</h1> : null}
              </div>
              <span className="text-sm text-muted">{query ? "搜索结果 · " : ""}{count.toLocaleString()} 个主题</span>
            </div>
            {focus && index.positions.has(focus) ? <DirectoryGuide index={index} position={focus} select={key => { if (key !== focus) update({ focus: key }); }} /> : null}
            {focus && !index.positions.has(focus) ? <p role="alert">目录位置已失效，<button className="text-primary underline" onClick={() => select("")}>返回全部主题</button></p> :
              !visible.length ? <TopicEmptyState onReset={() => update({ focus: "", q: "" })} /> :
                <CardFeed key={JSON.stringify([focus, query])} index={index} groups={visible} returnTo={returnTo} />}
          </div>
        </div>}
    </div>
  </main>;
}
