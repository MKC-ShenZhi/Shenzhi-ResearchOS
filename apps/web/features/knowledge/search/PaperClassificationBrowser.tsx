"use client";

import { useMemo, useState } from "react";
import { useInfiniteQuery } from "@tanstack/react-query";
import { useSearchParams } from "next/navigation";
import { ChevronDown, X } from "lucide-react";
import { useQuery } from "@tanstack/react-query";
import { fetchDiscoveryPapers, discoveryQueryRetry, type DiscoveryPaperDto } from "@/clients/backend/discovery";
import { getKnowledgeClient, type KnowledgePaperHit } from "@/clients/knowledge";
import { Button } from "@/components/ui/button";
import { conferenceQueryOptions } from "./conferences/conference-queries";
import { KnowledgeSearchHero } from "./components/search-hero";
import { KnowledgeResultCard } from "./components/result-card";

const dimensions = [
  { id: "venue", label: "发表载体", options: ["期刊", "会议系列", "会议论文集", "图书章节", "预印本平台", "学位论文 / 技术报告"] },
  { id: "index", label: "数据库与索引", options: ["WoS 核心合集", "EI Compendex", "Scopus", "CSCD", "CSSCI", "MEDLINE"] },
  { id: "catalog", label: "推荐目录与分级", options: ["CCF 国际刊会", "计算领域高质量期刊", "CAAI 推荐目录", "CAAI 推荐会议", "ICORE 会议排名", "其他学会分级目录"] },
  { id: "metrics", label: "期刊分区与指标", options: ["中科院历史分区", "JCR 学科分区", "JIF / JCI 等指标", "CiteScore", "SJR"] },
  { id: "publisher", label: "出版组织与品牌", options: ["Nature Portfolio", "Science 系列", "SPJ 合作期刊计划", "Cell Press", "IEEE / ACM 等"] },
  { id: "type", label: "单篇论文特征", options: ["内容与贡献类型", "会议正式长文", "Short / Demo / Findings", "版本与发表状态", "更正与撤稿"] },
  { id: "recognition", label: "成果表现与认定", options: ["引用表现", "ESI 高被引或热点", "最佳论文等奖项", "封面与编辑推荐", "单位成果认定"] },
];

const levelOptions: Record<string, string[]> = {
  "WoS 核心合集": ["SCIE", "SSCI", "CPCI"],
  "CCF 国际刊会": ["CCF A", "CCF B", "CCF C"],
  "计算领域高质量期刊": ["2025 版 T1", "2025 版 T2", "2025 版 T3"],
  "CAAI 推荐目录": ["A 类", "B 类", "C 类"],
  "CAAI 推荐会议": ["A 类", "B 类", "C 类"],
  "ICORE 会议排名": ["A*", "A", "B", "C"],
  "中科院历史分区": ["大类一区", "大类二区", "大类三区", "大类四区", "小类分区"],
  "JCR 学科分区": ["Q1", "Q2", "Q3", "Q4"],
};

const PAGE_SIZE = 20;

function toPaperHit(paper: DiscoveryPaperDto, rank: number): KnowledgePaperHit {
  return {
    id: paper.id,
    imageId: paper.image_id ?? null,
    title: paper.title,
    abstract: paper.abstract || null,
    authors: paper.authors,
    year: paper.year,
    venue: paper.venue,
    keywords: paper.keywords ?? [],
    subjects: paper.subjects ?? [],
    topics: paper.topics,
    score: null,
    rank,
    provenance: { source: "discovery" },
  };
}

export function PaperClassificationBrowser() {
  const params = useSearchParams();
  const [expandedDimension, setExpandedDimension] = useState<string | null>(null);
  const [selectedMeetingFilter, setMeetingFilter] = useState<{ conference: string; year: number } | null | undefined>(undefined);
  const [meetingDialogOpen, setMeetingDialogOpen] = useState(false);
  const [meetingSearch, setMeetingSearch] = useState("");
  const [pendingConference, setPendingConference] = useState<string | null>(null);
  const conferences = useQuery(conferenceQueryOptions());
  const urlMeetingFilter = useMemo(() => {
    const name = params.get("conference")?.trim();
    const conference = conferences.data?.items.find((item) => item.name === name);
    if (!conference) return null;
    const requestedYear = Number(params.get("year"));
    const year = conference.years.includes(requestedYear) ? requestedYear : (conference.years[0] ?? 0);
    return year ? { conference: conference.name, year } : null;
  }, [params, conferences.data]);
  const meetingFilter = selectedMeetingFilter === undefined ? urlMeetingFilter : selectedMeetingFilter;
  const [query, setQuery] = useState("");
  const discovery = useInfiniteQuery({
    queryKey: ["paper-classification-discovery"],
    queryFn: ({ pageParam }) => fetchDiscoveryPapers(pageParam, PAGE_SIZE),
    initialPageParam: null as string | null,
    getNextPageParam: (page) => page.has_more ? page.next_cursor ?? undefined : undefined,
    staleTime: 10 * 60 * 1000,
    retry: discoveryQueryRetry,
  });
  const meetingPapers = useInfiniteQuery({
    queryKey: ["knowledge", "paper-browse", "classification", meetingFilter],
    enabled: Boolean(meetingFilter), initialPageParam: 0,
    queryFn: ({ pageParam, signal }) => getKnowledgeClient().browsePapers({ conference: meetingFilter!.conference, year: meetingFilter!.year, limit: PAGE_SIZE, offset: pageParam }, signal),
    getNextPageParam: (page) => page.offset + page.results.length < page.total ? page.offset + page.results.length : undefined,
  });
  const papers = useMemo(() => discovery.data?.pages.flatMap((page) => page.items) ?? [], [discovery.data]);
  const results = useMemo(() => {
    const list = papers.filter((paper) => {
      const searchable = `${paper.title} ${paper.authors.join(" ")} ${paper.venue ?? ""} ${paper.abstract} ${(paper.keywords ?? []).join(" ")} ${(paper.subjects ?? []).join(" ")} ${(paper.topics ?? []).map((topic) => `${topic.nameZh ?? ""} ${topic.nameEn}`).join(" ")}`.toLocaleLowerCase();
      return !query || searchable.includes(query.toLocaleLowerCase());
    });
    return list;
  }, [papers, query]);
  const conferenceItems = conferences.data?.items ?? [];
  const visibleConferenceItems = conferenceItems.filter((item) => item.name.toLowerCase().includes(meetingSearch.trim().toLowerCase()) && item.years.length > 0);
  const visibleHits = meetingFilter ? meetingPapers.data?.pages.flatMap((page) => page.results) ?? [] : results.map(toPaperHit);

  return <div data-knowledge-library className="mx-auto max-w-[1120px] px-4 py-6 sm:px-6 lg:px-8 lg:py-8">
      <KnowledgeSearchHero initialQuery={query} onQueryChange={setQuery} onSearch={(text) => { if (text.trim()) window.location.assign(`/knowledge/search?q=${encodeURIComponent(text.trim())}`); }} />
      

      <section aria-label="论文分类筛选" className="rounded-2xl border border-line bg-card p-4 shadow-card sm:p-5">
        <div className="flex flex-wrap items-center justify-between gap-2">{dimensions.map((group) => <div key={group.id} className={`flex min-h-10 shrink-0 items-center rounded-lg border text-[13px] ${expandedDimension === group.id || (group.id === "venue" && meetingFilter) ? "border-primary/50 bg-primary-soft font-medium text-primary" : "border-line bg-card text-ink-2"}`}><button aria-expanded={expandedDimension === group.id} onClick={() => group.id === "venue" ? setMeetingDialogOpen(true) : setExpandedDimension(group.id)} className="inline-flex items-center gap-1.5 whitespace-nowrap px-2.5 py-2">{group.id === "venue" && meetingFilter ? `${meetingFilter.conference} · ${meetingFilter.year}` : group.label}<ChevronDown size={13}/></button>{group.id === "venue" && meetingFilter && <button aria-label="清除会议筛选" onClick={() => setMeetingFilter(null)} className="shrink-0 pr-2"><X size={13}/></button>}</div>)}</div>
        {expandedDimension && <div className="fixed inset-0 z-[100] flex items-center justify-center bg-black/40 p-4" onMouseDown={(event) => { if (event.target === event.currentTarget) setExpandedDimension(null); }}><section role="dialog" aria-modal="true" className="w-full max-w-xl rounded-2xl border border-line bg-card p-5 shadow-2xl"><header className="mb-4 flex items-center justify-between"><h2 className="font-semibold">{dimensions.find((item) => item.id === expandedDimension)?.label}</h2><button aria-label="关闭" onClick={() => setExpandedDimension(null)}><X className="size-5"/></button></header><div className="flex max-h-[60vh] flex-wrap gap-2 overflow-y-auto">{dimensions.find((item) => item.id === expandedDimension)?.options.flatMap((option) => (levelOptions[option] ?? [option]).map((value) => <span key={`${option}:${value}`} className="rounded-full border border-line bg-panel px-3 py-2 text-sm text-faint">{value}</span>))}</div></section></div>}
      </section>

      <section className="mt-5">
        {discovery.isPending && <div className="rounded-xl border border-line bg-card p-8 text-center text-sm text-muted">正在加载论文…</div>}
        {discovery.isError && <div role="alert" className="rounded-xl border border-line bg-card p-8 text-center"><p className="text-sm text-muted">论文列表暂时无法加载。</p><Button className="mt-3" size="sm" onClick={() => void discovery.refetch()}>重试</Button></div>}
        {discovery.data && results.length === 0 && <div className="rounded-xl border border-line bg-card p-10 text-center"><p className="font-medium">没有找到匹配的论文</p><p className="mt-1 text-sm text-muted">更换关键词后再试。</p><Button className="mt-4" size="sm" onClick={() => setQuery("")}>清空搜索</Button></div>}
        <div className="space-y-4">{visibleHits.map((hit, index) => <KnowledgeResultCard key={hit.id} hit={hit} index={index} returnTo="/knowledge/search?mode=classification" />)}</div>
        {(meetingFilter ? meetingPapers.hasNextPage : discovery.hasNextPage) && <div className="mt-5 flex justify-center"><Button variant="outline" onClick={() => void (meetingFilter ? meetingPapers.fetchNextPage() : discovery.fetchNextPage())} disabled={meetingFilter ? meetingPapers.isFetchingNextPage : discovery.isFetchingNextPage}>{(meetingFilter ? meetingPapers.isFetchingNextPage : discovery.isFetchingNextPage) ? "正在加载…" : "加载更多论文"}</Button></div>}
      </section>
      <p className="border-t border-line pt-4 text-xs leading-5 text-muted">论文列表来自本地论文发现数据。数据库与目录标签需要对应的逐篇收录记录；没有数据的条件不会被推断成已收录。</p>
      {meetingDialogOpen && <div className="fixed inset-0 z-[100] flex items-center justify-center bg-black/40 p-4" onMouseDown={(event) => { if (event.target === event.currentTarget) setMeetingDialogOpen(false); }}><div role="dialog" aria-modal="true" aria-label="选择会议和届次" className="flex max-h-[80vh] w-full max-w-3xl flex-col overflow-hidden rounded-2xl border border-line bg-card shadow-2xl"><header className="flex items-center justify-between border-b border-line px-5 py-4"><div><h2 className="font-semibold">选择会议与届次</h2><p className="mt-1 text-xs text-muted">选择会议系列，再选择要浏览的年份</p></div><button onClick={() => setMeetingDialogOpen(false)} aria-label="关闭"><X className="size-5"/></button></header><div className="grid min-h-0 flex-1 gap-4 p-5 md:grid-cols-[1fr_220px]"><div className="flex min-h-0 flex-col"><input value={meetingSearch} onChange={(event) => setMeetingSearch(event.target.value)} placeholder="搜索会议系列" className="h-10 rounded-lg border border-line px-3 text-sm outline-none focus:border-primary"/><div className="mt-2 min-h-0 flex-1 space-y-1 overflow-y-auto">{conferences.isPending ? <p className="p-3 text-sm text-muted">正在加载会议…</p> : conferences.isError ? <p className="p-3 text-sm text-muted">会议列表加载失败</p> : visibleConferenceItems.map((item) => <button key={item.name} onClick={() => setPendingConference(item.name)} className={`flex w-full justify-between rounded-lg px-3 py-2 text-left text-sm ${pendingConference === item.name ? "bg-primary-soft text-primary" : "hover:bg-panel"}`}>{item.name}<span className="text-xs text-muted">{item.paperCount.toLocaleString()} 篇</span></button>)}</div></div><div className="rounded-xl bg-panel p-3"><h3 className="mb-2 text-sm font-medium">{pendingConference ?? "先选择会议"}</h3>{conferenceItems.find((item) => item.name === pendingConference)?.years.map((year) => <button key={year} onClick={() => { setMeetingFilter({ conference: pendingConference!, year }); setMeetingDialogOpen(false); setPendingConference(null); }} className="mb-1.5 w-full rounded-lg border border-line bg-card px-3 py-2 text-left text-sm hover:border-primary hover:text-primary">{pendingConference} · {year}</button>)}</div></div></div></div>}
  </div>;
}


