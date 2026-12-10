"use client";

import { useQueries, useQuery } from "@tanstack/react-query";
import { SlidersHorizontal, X } from "lucide-react";
import Link from "next/link";
import { useSearchParams } from "next/navigation";
import { getNavigation, type NavigationItem } from "@/clients/knowledge/funding-navigation";
import { browseProjects, searchNsfcProjects } from "@/clients/knowledge/nsfc-projects";
import { ProjectCard } from "../nsfc-projects/ProjectCard";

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

const pageSize = 20;
const buttonClass = "rounded-md px-2.5 py-1.5 text-sm hover:bg-primary-soft";
const selectedClass = buttonClass + " bg-primary-soft font-semibold text-primary";

function levelQuery(id?: number, enabled = true) {
  return {
    queryKey: ["funding-navigation", id],
    queryFn: ({ signal }: { signal: AbortSignal }) => getNavigation(id, signal),
    enabled,
    staleTime: 300_000,
  };
}

function programIds(node: NavigationItem) {
  return node.references.filter(ref => ref.kind === "funding" && ref.targetId.startsWith("program:"))
    .map(ref => ref.targetId);
}

export function FundingIndex() {
  const params = useSearchParams();
  const root = useQuery(levelQuery());
  const fund = root.data?.items.find(item => item.label === "基金");
  const sourceQuery = useQuery(levelQuery(fund?.id, Boolean(fund)));
  const sources = sourceQuery.data?.items ?? [];
  const source = sources.find(item => item.label === params.get("source")) ?? sources[0];
  const directory = useQuery(levelQuery(source?.id, Boolean(source?.hasChildren)));
  const requested = params.getAll("category").slice(0, 8);
  // Child requests use numeric node IDs. The selected path still has to belong to the active source.
  const requestedIds = requested.map(value => /^\d+$/.test(value) ? Number(value) : undefined);
  const childQueries = useQueries({ queries: requestedIds.map(id =>
    levelQuery(id, id !== undefined && Number.isSafeInteger(id))) });
  const rows: { choices: NavigationItem[]; selected?: NavigationItem }[] = [];
  const selected: NavigationItem[] = [];
  let choices = directory.data?.items ?? [];
  for (const [depth, value] of requested.entries()) {
    const node = choices.find(item => String(item.id) === value);
    if (!node) break;
    rows.push({ choices, selected: node });
    selected.push(node);
    choices = childQueries[depth]?.data?.items ?? [];
  }
  if (choices.length) rows.push({ choices });

  const current = selected.at(-1);
  const childLevel = current?.hasChildren ? childQueries[selected.length - 1] : undefined;
  const nsfc = source?.references.some(ref => ref.kind === "funding" && ref.targetId === "agency:NSFC");
  const ids = current ? [...new Set([...programIds(current), ...choices.flatMap(programIds)])] : [];
  const canList = Boolean(nsfc && selected.length === requested.length && (!current || ids.length));
  const keyword = params.get("keyword") ?? "";
  const year = params.get("year") ?? "";
  const status = params.get("status") ?? "";
  const requestedPage = Number(params.get("page"));
  const page = Number.isSafeInteger(requestedPage) && requestedPage > 0 && requestedPage < 100_000 ? requestedPage : 1;
  const panelOpen = params.get("sidebar") !== "closed";
  const request = new URLSearchParams({ q: keyword, limit: String(pageSize), offset: String((page - 1) * pageSize) });
  if (year) request.set("year", year);
  if (status) request.set("status", status);
  ids.forEach(id => request.append("program_ids", id));
  const projectScope = ids.join("\u001f");
  const needsCatalogue = Boolean(current || year || status || params.get("filters") === "1");
  const livePage = useQuery({
    queryKey: ["funding-index-page", keyword, page],
    queryFn: ({ signal }) => searchNsfcProjects(keyword, pageSize, (page - 1) * pageSize, "", signal),
    enabled: canList && !current && !year && !status,
    staleTime: 300_000,
    retry: false,
  });
  const projects = useQuery<Awaited<ReturnType<typeof browseProjects>>>({
    queryKey: ["funding-index", projectScope, request.toString()],
    placeholderData: (previous, previousQuery) => previousQuery?.queryKey[1] === projectScope ? previous : undefined,
    queryFn: ({ signal }) => browseProjects(request, signal),
    enabled: canList && needsCatalogue,
    staleTime: 300_000,
    retry: false,
  });

  function update(change: Record<string, string | string[]>) {
    const next = new URLSearchParams(window.location.search);
    if (!("page" in change) && !("sidebar" in change)) next.delete("page");
    for (const [key, value] of Object.entries(change)) {
      next.delete(key);
      for (const entry of Array.isArray(value) ? value : [value]) if (entry) next.append(key, entry);
    }
    window.history.replaceState(null, "", next.size ? "?" + next : window.location.pathname);
  }

  function chooseCategory(path: NavigationItem[]) {
    update({ category: path.map(item => String(item.id)), year: "", status: "" });
  }

  const detail = new URLSearchParams(params);
  detail.set("from", "funding-index");
  const facets = canList ? projects.data : undefined;
  const filtered = Boolean(current || year || status);
  const visibleResults = filtered ? projects : livePage;
  const data = canList ? visibleResults.data : undefined;
  const loadingDirectory = Boolean(source?.hasChildren && directory.isPending) ||
    Boolean(current?.hasChildren && childLevel?.isPending);
  const activeDirectoryError = directory.isError ? directory : childLevel?.isError ? childLevel : undefined;

  return (
    <main className="mx-auto w-full min-w-0 max-w-6xl space-y-4 px-4 py-6 text-ink sm:px-6">
      <Link href="/knowledge/funding" className="text-sm text-primary">返回项目基金库</Link>
      <h1 className="text-2xl font-bold sm:text-3xl">基金索引</h1>
      {root.isError || sourceQuery.isError ? (
        <p role="alert">基金来源加载失败。 <button className="text-primary" onClick={() => void (root.isError ? root.refetch() : sourceQuery.refetch())}>重试</button></p>
      ) : root.isPending || Boolean(fund && sourceQuery.isPending) ? (
        <p role="status">正在加载资助来源…</p>
      ) : !source ? <p>底座暂无基金目录。</p> : <>
        <nav aria-label="资助来源" className="flex flex-wrap gap-1 rounded-xl border border-line bg-card p-1.5">
          {sources.map(item => (
            <button key={item.id} type="button" aria-pressed={item.id === source.id}
              className={item.id === source.id ? selectedClass : buttonClass}
              onClick={() => update({ source: item.label, category: [], year: "", status: "", keyword: "" })}>
              {item.label}
            </button>
          ))}
        </nav>
        {canList && (
          <form role="search" key={keyword} className="flex gap-2" onSubmit={event => {
            event.preventDefault();
            update({ keyword: String(new FormData(event.currentTarget).get("q") ?? "").trim() });
          }}>
            <input name="q" type="search" defaultValue={keyword} maxLength={100} aria-label="搜索当前范围的项目"
              placeholder="项目名称、批准号或负责人" className="min-w-0 flex-1 rounded-xl border border-line bg-card px-3 py-2" />
            <button className="rounded-lg bg-primary px-4 text-primary-foreground">搜索</button>
          </form>
        )}
        <section aria-label="项目结果" className="space-y-3">
          <div className="rounded-xl border border-line bg-card">
            <div className="flex flex-wrap items-center gap-2 px-3 py-2 text-sm">
              <button type="button" aria-controls="index-filters" aria-expanded={panelOpen}
                className="inline-flex items-center gap-1 rounded-md border border-line px-2 py-1 text-primary"
                onClick={() => update({ sidebar: panelOpen ? "closed" : "" })}>
                <SlidersHorizontal size={15} aria-hidden="true" />{panelOpen ? "收起筛选" : "展开筛选"}
              </button>
              <span>{[source.label, ...selected.map(item => item.label)].join(" › ")}</span>
              {year && <span>{year} 年批准</span>}
              {status && <span>{status}</span>}
              {(requested.length > 0 || year || status) && (
                <button className="p-1 text-primary" type="button" aria-label="清除分类、年份和状态" onClick={() => chooseCategory([])}>
                  <X size={16} aria-hidden="true" />
                </button>
              )}
              {data && <span aria-live="polite" className="ml-auto text-muted">{visibleResults.isPlaceholderData ? "正在更新项目…" : data.total.toLocaleString() + " 个项目"}</span>}
            </div>
            <div id="index-filters" hidden={!panelOpen}>
              {rows.map(({ choices: options, selected: active }, depth) => (
                <div key={depth} className="flex flex-wrap items-center gap-1 border-t border-line px-3 py-2">
                  <span className="mr-2 text-xs text-muted">{rowLabels[source.label]?.[depth] ?? "资助分类"}</span>
                  <button type="button" aria-pressed={!active} className={active ? buttonClass : selectedClass}
                    onClick={() => chooseCategory(selected.slice(0, depth))}>全部</button>
                  {options.map(item => <button key={item.id} type="button" aria-pressed={active?.id === item.id}
                    className={active?.id === item.id ? selectedClass : buttonClass}
                    onClick={() => chooseCategory([...selected.slice(0, depth), item])}>{item.label}</button>)}
                </div>
              ))}
              {activeDirectoryError ? (
                <p role="alert" className="px-3 py-2 text-sm">分类加载失败。 <button className="text-primary" onClick={() => void activeDirectoryError.refetch()}>重试</button></p>
              ) : loadingDirectory && <p role="status" className="px-3 py-2 text-sm text-muted">正在加载分类…</p>}
              {canList && !facets && !current && <div className="border-t border-line px-3 py-2 text-sm">
                {needsCatalogue && projects.isPending ? <span role="status">正在读取完整目录以生成筛选条件…</span> : (
                  <button type="button" className="text-primary" onClick={() => {
                    if (projects.isError) void projects.refetch();
                    else update({ filters: "1", page: params.get("page") ?? "" });
                  }}>{projects.isError ? "全量目录加载失败，重试" : "加载年份和状态筛选"}</button>
                )}
              </div>}
              {facets && <div className="flex flex-wrap gap-3 border-t border-line px-3 py-2 text-sm">
                <label className="flex items-center gap-2">批准年份
                  <select className="rounded-md border border-line bg-background p-1" value={year} onChange={e => update({ year: e.target.value })}>
                    <option value="">不限</option>
                    {facets.years.map(value => <option key={value}>{value}</option>)}
                  </select>
                </label>
                <label className="flex items-center gap-2">项目状态
                  <select className="rounded-md border border-line bg-background p-1" value={status} onChange={e => update({ status: e.target.value })}>
                    <option value="">不限</option>
                    {facets.statuses.map(value => <option key={value}>{value}</option>)}
                  </select>
                </label>
              </div>}
            </div>
          </div>
          {!canList ? !loadingDirectory && !activeDirectoryError && (
            <p className="rounded-xl border border-line bg-card p-4 text-sm text-muted">
              {requested.length !== selected.length ? "当前分类链接不可用，可清除分类后重新选择。" : "底座提供了这个范围的目录，暂未提供可用于查询项目列表的关联。"}
            </p>
          ) : visibleResults.isError ? (
            <p role="alert">项目列表加载失败。 <button className="text-primary" onClick={() => void visibleResults.refetch()}>重试</button></p>
          ) : !data ? <p role="status">{filtered ? "正在读取完整目录并筛选项目…" : "正在加载项目…"}</p> : <>
            {current?.hasChildren && choices.some(item => !programIds(item).length) &&
              <p className="text-sm text-muted">此范围的结果覆盖已关联的项目类型。</p>}
            {data.items.length === 0 ? (!visibleResults.isPlaceholderData && <p>没有符合条件的项目。</p>) :
              <ul className="@container space-y-2.5">
                {data.items.map(project => <li key={project.awardNumber} id={"project-" + project.awardNumber}>
                  <ProjectCard project={project} detailQuery={"?" + detail} linkEnabled={!visibleResults.isPlaceholderData} />
                </li>)}
              </ul>}
            <nav aria-label="项目分页" className="flex items-center gap-4 text-sm">
              <button className="text-primary disabled:text-muted" type="button" disabled={visibleResults.isPlaceholderData || page <= 1}
                onClick={() => update({ page: page > 2 ? String(page - 1) : "" })}>上一页</button>
              <span>{page} / {Math.max(1, Math.ceil(data.total / pageSize))}</span>
              <button className="text-primary disabled:text-muted" type="button" disabled={visibleResults.isPlaceholderData || page * pageSize >= data.total}
                onClick={() => update({ page: String(page + 1) })}>下一页</button>
            </nav>
          </>}
        </section>
      </>}
    </main>
  );
}
