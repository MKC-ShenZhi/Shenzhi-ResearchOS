"use client";

import { ChevronRight, FolderTree } from "lucide-react";
import { useMemo } from "react";
import { directorySummary, nodeTitle, type TopicIndex } from "./curated-catalogue";

export function DirectoryGuide({ index, position, select }: {
  index: TopicIndex; position: string; select: (key: string) => void;
}) {
  const summary = useMemo(() => directorySummary(index, position), [index, position]);
  const entry = index.positions.get(position);
  if (!entry || !summary) return null;
  const title = nodeTitle(entry.node).replace(/的子主题$/, "");
  const names = summary.directions.slice(0, 4).map(key => nodeTitle(index.positions.get(key)!.node).replace(/的子主题$/, ""));
  const providedDescription = entry.node.descriptionZh?.trim() || entry.node.descriptionEn?.trim();
  const description = providedDescription ||
    (names.length ? `从${names.join("、")}${summary.directions.length > names.length ? "等" : ""}方向，浏览${title}下的研究主题。` : `浏览${title}下的研究主题，或从左侧目录切换其他方向。`);
  return <section aria-label={`${title}目录导引`} className="mb-8 overflow-hidden rounded-2xl border border-line bg-card">
    <div className="bg-gradient-to-br from-primary/10 via-primary/5 to-transparent p-5 sm:p-6">
      <nav aria-label="当前目录路径" className="mb-5 flex flex-wrap items-center gap-1 text-sm text-muted">
        <button type="button" onClick={() => select("")} className="rounded px-1 py-1 hover:text-primary">全部主题</button>
        {summary.path.map(key => <span key={key} className="inline-flex items-center gap-1">
          <ChevronRight size={14} aria-hidden="true" />
          <button type="button" aria-current={key === position ? "location" : undefined} onClick={() => select(key)}
            className={"rounded px-1 py-1 hover:text-primary " + (key === position ? "font-semibold text-primary" : "")}>
            {nodeTitle(index.positions.get(key)!.node).replace(/的子主题$/, "")}
          </button>
        </span>)}
      </nav>
      <div className="flex items-start gap-3">
        <span className="rounded-xl bg-primary/10 p-3 text-primary"><FolderTree size={25} aria-hidden="true" /></span>
        <div className="min-w-0">
          <h1 className="text-2xl font-semibold text-ink">{title}</h1>
          {entry.node.nameEn && entry.node.nameEn !== title ? <p className="mt-1 text-sm text-muted">{entry.node.nameEn}</p> : null}
          <p className="mt-3 max-w-3xl text-sm leading-7 text-muted">{description}{!providedDescription ? <span className="ml-1">（生成描述）</span> : null}</p>
        </div>
      </div>
      <dl className="mt-5 flex flex-wrap gap-x-8 gap-y-3 text-sm">
        <div><dt className="text-muted">下属主题</dt><dd className="mt-1 text-lg font-semibold text-ink">{summary.topicCount.toLocaleString()}</dd></div>
        <div><dt className="text-muted">已开启论文关联</dt><dd className="mt-1 text-lg font-semibold text-ink">{summary.matchedCount.toLocaleString()}</dd></div>
        {summary.directions.length ? <div><dt className="text-muted">下级方向</dt><dd className="mt-1 text-lg font-semibold text-ink">{summary.directions.length}</dd></div> : null}
      </dl>
    </div>
  </section>;
}
