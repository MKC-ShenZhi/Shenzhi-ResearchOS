"use client";

import { useQuery } from "@tanstack/react-query";
import Link from "next/link";
import { paperHref } from "@/lib/navigation/paper";
import { useState } from "react";
import { getFundingEntity, getNavigation, type NavigationItem } from "@/clients/knowledge/funding-navigation";

function useLevel(parentId?: number, enabled = true) {
  return useQuery({
    queryKey: ["knowledge", "funding-navigation", parentId ?? "root"],
    queryFn: ({ signal }) => getNavigation(parentId, signal),
    enabled,
    staleTime: 300_000,
  });
}

function Retry({ retry }: { retry: () => void }) {
  return <p role="alert">加载失败。<button className="text-primary underline" onClick={retry}>重试</button></p>;
}

function Entity({ id }: { id: string }) {
  const query = useQuery({
    queryKey: ["knowledge", "funding-entity", id],
    queryFn: ({ signal }) => getFundingEntity(id, signal),
  });
  if (query.isError) return <Retry retry={query.refetch} />;
  if (!query.data) return <p role="status">正在加载基金资料…</p>;
  const entity = query.data;
  return <div className="rounded-lg bg-primary-soft p-3 text-sm">
    <strong>{entity.name}</strong>
    {entity.programCategory && <p>项目数据分类 · {entity.programCategory}</p>}
    {entity.navigationCategories.length > 0 && <p>导引分类 · {entity.navigationCategories.join("、")}</p>}
  </div>;
}

function References({ item }: { item: NavigationItem }) {
  return item.references.map(({ kind, targetId }) => {
    if (kind === "funding") return <Entity key={targetId} id={targetId} />;
    const id = encodeURIComponent(targetId);
    if (kind === "paper") return <Link className="text-primary underline" key={kind + id} href={paperHref(targetId, { mode: "create", source: "/knowledge/funding" })}>查看论文</Link>;
    if (kind === "supporting_project") return <Link className="text-primary underline" key={kind + id} href={`/knowledge/nsfc-projects/${id}`}>资助项目 {targetId}</Link>;
    return null;
  });
}

export function FundingGuide() {
  const root = useLevel();
  const [path, setPath] = useState<NavigationItem[]>([]);
  const fund = root.data?.items.find((item) => item.label === "基金");
  const current = path.at(-1) ?? fund;
  const level = useLevel(current?.id, !!current?.hasChildren);

  return <section aria-label="基金导引" className="space-y-3 rounded-xl border border-line bg-card p-5">
    <h2 className="text-lg font-semibold">基金导引</h2>
    {path.length > 0 && <nav aria-label="基金导引路径" className="flex flex-wrap gap-2 text-sm">
      <button className="text-primary" onClick={() => setPath([])}>全部基金</button>
      {path.map((item, i) => <span key={item.id}> / <button onClick={() => setPath(path.slice(0, i + 1))}>{item.label}</button></span>)}
    </nav>}
    {current?.partial && <p className="text-sm text-muted">此分类展示部分收录内容。</p>}
    {current && <References item={current} />}
    {path.some(node => node.references.some(ref => ref.targetId === "agency:NSFC")) &&
      current?.references.filter(ref => ref.kind === "funding" && ref.targetId.startsWith("program:")).map(ref =>
        <Link key={ref.targetId} className="inline-block text-sm text-primary underline" href={`/knowledge/funding?${new URLSearchParams({ program: ref.targetId })}`}>
          筛选此类别的国自然项目
        </Link>)}
    {root.isError ? <Retry retry={root.refetch} /> : root.isPending ? <p role="status">正在加载基金目录…</p>
      : !fund ? <p>暂无基金目录。</p> : current?.hasChildren && (
        level.isError ? <Retry retry={level.refetch} /> : level.isPending ? <p role="status">正在加载分类…</p>
        : level.data.items.length === 0 ? <p>暂无子项。</p> : <ul className="grid gap-2 sm:grid-cols-2">
          {level.data.items.map((item) => <li key={item.id} className="space-y-2 rounded-lg border border-line p-3 text-sm">
            {item.hasChildren ? <button className="w-full text-left font-medium text-primary hover:underline" onClick={() => setPath([...path, item])}>{item.label} ›</button>
              : <><p className="font-medium">{item.label}</p><div className="flex flex-wrap gap-3"><References item={item} /></div></>}
            {item.partial && <span className="text-xs text-muted">部分收录</span>}
          </li>)}
        </ul>
      )}
  </section>;
}
