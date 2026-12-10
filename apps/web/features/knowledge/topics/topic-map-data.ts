import { withMapText } from "./map-text";
import { useQuery } from "@tanstack/react-query";
import { curated, type Topic } from "@/clients/knowledge/curated";
import type { KnowledgeTopic } from "@/clients/knowledge";
import { topicHref } from "./topic-url-state";
import { indexTopics } from "./curated-index";

export function mapCardTopic(raw: Topic, ancestors: string[]): KnowledgeTopic {
  const node = withMapText(raw);
  const category = ancestors.at(-1) || "研究主题";
  return {
    id: node.id, nameZh: node.nameZh || node.nameEn || node.id, nameEn: node.nameEn || "",
    descriptionZh: node.descriptionZh || "", descriptionEn: node.descriptionEn || "",
    category: node.parentId || category, categoryName: category,
    imagePath: node.imagePath ?? null, author: "ShenZhi",
    followersCount: 0, // Compatibility field only. The card reads live interaction counts.
    paperCount: node.paperCount ?? 0, enabled: true, subjectQuery: "",
  };
}

export function useTopicTree(enabled = true) {
  return useQuery({
    queryKey: ["knowledge", "curated-tree"],
    staleTime: 300000,
    queryFn: async ({signal}) => indexTopics((await curated.tree(signal)).tree),
    structuralSharing: false,
    enabled,
  });
}

export function mapDetailHref(id: string, occurrence: string, mapUrl: string) {
  const url = new URL(topicHref(id, mapUrl), "https://local.invalid");
  url.searchParams.set("occurrence", occurrence);
  return url.pathname + url.search;
}
