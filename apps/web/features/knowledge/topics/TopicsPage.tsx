"use client";

import Link from "next/link";
import { Map } from "lucide-react";
import { TopicMap } from "./TopicMap";
import { useQuery } from "@tanstack/react-query";
import { usePathname, useRouter, useSearchParams } from "next/navigation";
import { getKnowledgeClient } from "@/clients/knowledge";
import { useCurrentInternalPath } from "@/hooks/use-current-internal-path";
import { useClearSearchRestoration } from "@/hooks/use-search-restoration";
import { TopicCategoryTabs } from "./topic-category-tabs";
import { TopicGrid } from "./topic-grid";
import { TopicResults } from "./topic-results";
import { filterTopics, groupTopics, readTopicViewState, updateTopicViewParams } from "./topic-url-state";
import { TopicEmptyState, TopicErrorState, TopicLoadingState } from "./topic-states";
import { TopicSearch } from "./topic-search";
import { selectFeaturedTopics, TOPICS_QUERY_KEY } from "./topic-metadata";
import { knowledgeQueryRetry } from "../retry";

export function TopicsPage() {
  const params = useSearchParams();
  return params.get("map") === "1" ? <TopicMap /> : <Catalogue />;
}

function Catalogue() {
  const router = useRouter();
  const clearRestoration = useClearSearchRestoration("/knowledge/topics");
  const pathname = usePathname();
  const searchParams = useSearchParams();
  const returnTo = useCurrentInternalPath();
  const state = readTopicViewState(new URLSearchParams(searchParams.toString()));
  const { data, isPending, isError, refetch } = useQuery({
    queryKey: TOPICS_QUERY_KEY,
    retry: knowledgeQueryRetry,
    queryFn: ({ signal }) => getKnowledgeClient().topics(signal),
    staleTime: 15 * 60_000,
    gcTime: 30 * 60_000,
  });

  const updateState = (next: Partial<typeof state>) => {
    const params = updateTopicViewParams(new URLSearchParams(searchParams.toString()), next);
    const nextState = readTopicViewState(params);
    if (!nextState.query && !nextState.category) clearRestoration();
    if (params.toString() === searchParams.toString()) return;
    router.push(`${pathname}${params.size ? `?${params.toString()}` : ""}`, { scroll: false });
  };

  const topics = data?.items ?? [];
  const visibleTopics = filterTopics(topics, state);
  const featuredTopics = state.category || state.query ? [] : selectFeaturedTopics(topics);
  const groups = groupTopics(visibleTopics);

  return (
    <main className="min-h-screen bg-background px-4 py-7 sm:px-6 lg:px-8">
      <div className="mx-auto max-w-[1180px]">
        <header className="mb-7">
          <div className="mb-4 flex items-center gap-3"><div className="min-w-0 flex-1"><TopicSearch value={state.query} onSearch={(query) => updateState({ query })} /></div>
            <Link className="inline-flex items-center gap-2 rounded-full border border-line px-4 py-2 text-sm text-ink hover:bg-chip"
              href={pathname + "?" + new URLSearchParams([...searchParams.entries(), ["map", "1"]])}>
              <Map size={18}/>主题地图
            </Link>
          </div>
          <TopicCategoryTabs categories={data?.categories ?? []} value={state.category} onChange={(category) => updateState({ category })} />
        </header>
        {isPending ? <TopicLoadingState /> : isError ? <TopicErrorState onRetry={() => void refetch()} /> : visibleTopics.length === 0 ? <TopicEmptyState onReset={() => updateState({ query: "", category: "" })} /> : state.category || state.query ? (
          <TopicResults key={JSON.stringify([state.query, state.category])} topics={visibleTopics} returnTo={returnTo} />
        ) : (
          <div className="space-y-10">
            {featuredTopics.length > 0 ? <section><div className="mb-3 flex items-center justify-between gap-4"><h2 className="text-2xl font-semibold tracking-tight text-ink">精选主题</h2><span className="text-sm text-muted">{data?.total ?? 0} 个主题</span></div><TopicGrid topics={featuredTopics} returnTo={returnTo} featured /></section> : null}
            {groups.map(([category, categoryTopics], index) => <section key={category}><div className="mb-3 flex items-center justify-between gap-4"><h2 className="text-2xl font-semibold tracking-tight text-ink">{categoryTopics[0].categoryName}</h2><span className="text-sm text-muted">{categoryTopics.length} 个主题</span></div><TopicGrid topics={categoryTopics} returnTo={returnTo} carousel={categoryTopics.length > 3} deferred={index > 0} /></section>)}
          </div>
        )}
      </div>
    </main>
  );
}
