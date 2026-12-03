"use client";

import { useQuery, keepPreviousData } from "@tanstack/react-query";
import { ArrowUpRight } from "lucide-react";
import Link from "next/link";
import { FundingGuide } from "../funding/components/funding-guide";
import { useSearchParams } from "next/navigation";
import { browseProjects, type ProjectSummary } from "@/clients/knowledge/nsfc-projects";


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

function FilterSelect({ label, value, options, onChange }: {
  label: string; value: string; options: (string | number)[]; onChange: (value: string) => void;
}) {
  return <select aria-label={label} value={value} onChange={(event) => onChange(event.target.value)}
    className="min-w-0 max-w-48 rounded-lg border border-line bg-background px-3 py-2 text-sm">
    <option value="">{label}</option>
    {options.map((v) => <option key={v} value={v}>{String(v).replace(/^program:/, "")}</option>)}
  </select>;
}

export function NsfcProjectDirectory() {
  const params = useSearchParams();
  const query = params.get("projectQuery") ?? "";
  const requestedPage = Number(params.get("page"));
  const page = Number.isSafeInteger(requestedPage) && requestedPage > 0 ? requestedPage : 1;
  const limit = params.get("size") === "50" ? 50 : 20;
  const request = new URLSearchParams({ q: query, limit: String(limit), offset: String((page - 1) * limit) });
  for (const key of ["program", "year", "status", "institution", "papers", "keyword", "order"]) {
    const value = params.get(key);
    if (value) request.set(key, value);
  }
  const result = useQuery({
    queryKey: ["knowledge", "project-directory", request.toString()],
    queryFn: ({ signal }) => browseProjects(request, signal),
    placeholderData: keepPreviousData,
    staleTime: 300_000,
  });
  const update = (key: string, value: string) => {
    const next = new URLSearchParams(window.location.search);
    next.delete("page");
    if (value) next.set(key, value);
    else next.delete(key);
    window.history.pushState(null, "", `/knowledge/funding?${next}`);
  };
  const data = result.data;
  const detail = new URLSearchParams(params);
  if (query) detail.set("q", query);
  detail.delete("projectQuery");
  const pages = Math.ceil((data?.total ?? 0) / limit);
  return <section className="space-y-4" aria-label="国自然项目">
    <div className="space-y-3 rounded-xl border border-line bg-card p-4">
      <form role="search" key={query} className="flex gap-2" onSubmit={(e) => {
        e.preventDefault();
        update("projectQuery", String(new FormData(e.currentTarget).get("q") ?? "").trim());
      }}>
        <input type="search" name="q" defaultValue={query} maxLength={200} aria-label="搜索国自然项目"
          placeholder="批准号、项目名称、关键词、负责人或依托单位"
          className="min-w-0 flex-1 rounded-lg border border-line bg-background px-4 py-2 text-sm" />
        <button className="rounded-lg bg-primary px-4 py-2 text-sm text-primary-foreground">搜索</button>
      </form>
      <div className="flex flex-wrap items-center gap-2">
        <span className="rounded-lg border border-line px-3 py-2 text-sm text-muted" title="项目数据暂未提供学部或学科">学部 / 学科 · 暂无数据</span>
        <FilterSelect label="项目类别" value={params.get("program") ?? ""} options={data?.programs ?? []} onChange={v => update("program", v)} />
        <FilterSelect label="批准年份" value={params.get("year") ?? ""} options={data?.years ?? []} onChange={v => update("year", v)} />
        <FilterSelect label="项目状态" value={params.get("status") ?? ""} options={data?.statuses ?? []} onChange={v => update("status", v)} />
        <FilterSelect label="依托单位" value={params.get("institution") ?? ""} options={data?.institutions ?? []} onChange={v => update("institution", v)} />
        <details open={params.has("papers") || undefined} className="text-sm"><summary className="cursor-pointer">更多筛选</summary>
          <label className="flex items-center gap-2 p-2"><input type="checkbox" checked={params.get("papers") === "true"} onChange={e => update("papers", e.target.checked ? "true" : "")} />有关联论文</label>
        </details>
        <Link className="ml-auto text-sm text-primary" href="/knowledge/funding">重置</Link>
      </div>
      {params.get("keyword") && <button onClick={() => update("keyword", "")} className="text-sm text-primary">研究关键词：{params.get("keyword")} ×</button>}
    </div>
    <details className="rounded-xl border border-line bg-card p-3"><summary className="cursor-pointer text-sm font-medium">按基金目录浏览</summary><FundingGuide /></details>
    {result.isError ? <p role="alert">项目加载失败。<button className="text-primary" onClick={() => void result.refetch()}>重试</button></p>
      : !data || result.isPlaceholderData ? <p role="status">正在加载项目…</p> : <>
        <div className="flex items-center justify-between text-sm">
          <span aria-live="polite">共 {data.total.toLocaleString()} 个项目</span>
          <select aria-label="批准年份排序" value={params.get("order") ?? "desc"} onChange={e => update("order", e.target.value)}>
            <option value="desc">批准年份：由新到旧</option><option value="asc">批准年份：由旧到新</option>
          </select>
        </div>
        {data.items.length === 0 && <p>没有找到匹配的项目。</p>}
        <ul className="@container space-y-2.5">{data.items.map(project =>
          <li id={`project-${project.awardNumber}`} key={project.awardNumber}>
            <ProjectCard project={project} detailQuery={detail.size ? `?${detail}` : ""} />
          </li>)}</ul>
        <div className="flex flex-wrap items-center gap-4 text-sm">
          <select aria-label="每页条数" value={limit} onChange={e => update("size", e.target.value)}>
            <option value="20">每页 20 条</option><option value="50">每页 50 条</option>
          </select>
          <button className="ml-auto text-primary disabled:text-muted" disabled={page <= 1} onClick={() => update("page", String(page - 1))}>上一页</button>
          <span>{page} / {Math.max(page, pages)}</span>
          <button className="text-primary disabled:text-muted" disabled={page >= pages} onClick={() => update("page", String(page + 1))}>下一页</button>
        </div>
      </>}
  </section>;
}
