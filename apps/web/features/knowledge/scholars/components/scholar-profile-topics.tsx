"use client";

import { useQuery } from "@tanstack/react-query";
import { BffKnowledgeClient } from "@/clients/knowledge/bff";
import { ScholarTopics } from "./profile-parts";

const client = new BffKnowledgeClient();

export function ScholarProfileTopics({
  topics,
  compact = false,
}: {
  topics: string[];
  compact?: boolean;
}) {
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

  return (
    <ScholarTopics
      compact={compact}
      className={compact
        ? "mt-0.5 grid min-w-0 grid-cols-3 gap-2"
        : "mt-0"}
      topics={topics.map((topic) => ambiguous.has(topic) ? topic : englishByChinese.get(topic) || topic)}
    />
  );
}
