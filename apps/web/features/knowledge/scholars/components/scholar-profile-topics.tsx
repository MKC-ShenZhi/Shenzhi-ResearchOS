"use client";

import { useQuery } from "@tanstack/react-query";
import { BffKnowledgeClient } from "@/clients/knowledge/bff";
import { ScholarTopics } from "./profile-parts";

const client = new BffKnowledgeClient();

export function ScholarProfileTopics({ topics }: { topics: string[] }) {
  const { data } = useQuery({
    queryKey: ["scholar-topic-english-names"],
    queryFn: ({ signal }) => client.topics(signal),
    enabled: topics.some((topic) => /[^\x00-\x7F]/.test(topic)),
    retry: false,
    staleTime: 5 * 60_000,
  });

  const englishByChinese = new Map<string, string>();
  const ambiguous = new Set<string>();
  for (const item of data?.items ?? []) {
    const chinese = item.nameZh.trim();
    const english = item.nameEn.trim();
    if (!chinese || !english) continue;
    const existing = englishByChinese.get(chinese);
    if (existing && existing !== english) ambiguous.add(chinese);
    else englishByChinese.set(chinese, english);
  }

  return <ScholarTopics className="mt-0" topics={topics.map((topic) => ambiguous.has(topic) ? topic : englishByChinese.get(topic) || topic)} />;
}
